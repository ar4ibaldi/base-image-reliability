"""Current state of retired tags on Docker Hub.

repo-info stops listing a tag when it leaves the image definitions, but the tag can still be pulled and
could still change. Docker Hub shows only the current state of a tag. Comparing that state with the last
image seen in repo-info shows whether the tag changed later (needed for H4).
"""

from __future__ import annotations

import time
from pathlib import Path

import pandas as pd
import requests

from image_tools.download import ManifestEntry, get_json

TAG_URL = "https://hub.docker.com/v2/repositories/library/{repository}/tags/{tag}"
COLUMNS = ["repository", "tag", "result", "hub_digest", "hub_pushed_at"]


def parse_tag(data: dict) -> tuple[str, str | None, str | None]:
    """Result, digest and push time of the ``linux/amd64`` image in one Docker Hub tag response."""
    images = [image for image in data.get("images", [])
              if image.get("os") == "linux" and image.get("architecture") == "amd64"]
    if not images:
        return "no_amd64", None, None
    if len(images) > 1:
        raise ValueError(f"{data.get('name')}: more than one linux/amd64 image")
    return "found", images[0]["digest"], images[0].get("last_pushed")


def fetch_tags(session: requests.Session, tags: pd.DataFrame, raw_dir: Path,
               pause: float = 0.3) -> tuple[pd.DataFrame, list[ManifestEntry]]:
    """Ask Docker Hub for every row (``repository``, ``tag``) of ``tags``, with a short pause in between.

    ``result`` is ``found``, ``no_amd64``, ``not_found`` (404) or ``error`` (failed after all retries).
    """
    rows, manifest = [], []
    for repository, tag in tags[["repository", "tag"]].itertuples(index=False):
        result, digest, pushed_at = "not_found", None, None
        try:
            data, entry = get_json(session, "hub.docker.com", TAG_URL.format(repository=repository, tag=tag),
                                   raw_dir / repository / f"{tag}.json", retries=5, missing_ok=True)
        except requests.RequestException:
            result = "error"
        else:
            if entry:
                manifest.append(entry)
                result, digest, pushed_at = parse_tag(data)
        rows.append((repository, tag, result, digest, pushed_at))
        time.sleep(pause)
    return pd.DataFrame(rows, columns=COLUMNS), manifest


def compare(known_digest: pd.Series, result: pd.Series, hub_digest: pd.Series) -> pd.Series:
    """Outcome of the check, as defined in HYPOTHESES.md.

    ``same``: consistent with no later change. ``different``: the tag changed later. Otherwise the tag
    cannot be checked, and the reason (``not_found``, ``no_amd64``, ``error``) is kept.
    """
    same = known_digest.eq(hub_digest).map({True: "same", False: "different"})
    return same.where(result.eq("found"), result)


def load_tags(path: Path) -> pd.DataFrame:
    """Read ``dockerhub_tags.csv``. The push times are written with a different number of decimals, so the
    format is given explicitly; otherwise pandas would leave them as text."""
    table = pd.read_csv(path, dtype={"tag": str})
    table["hub_pushed_at"] = pd.to_datetime(table["hub_pushed_at"], utc=True, format="ISO8601")
    return table


def observation_delay(hub: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """How long after the push to Docker Hub did repo-info first record an image?

    This can be measured only for the **last** image of every retired tag, because Docker Hub keeps the push
    time of the current image only. The image on Docker Hub must be the last one in repo-info. If it is an older one,
    the tag was set back, and the push time could belong to this later step. Baseline images are left
    out, because their first observation is the start of the study.
    """
    seen = events[events["kind"].eq("exact") & events["digest"].notna()].sort_values("observed_at")
    last_digest = seen.drop_duplicates(["repository", "tag"], keep="last")[["repository", "tag", "digest"]]
    first_seen = (seen.drop_duplicates(["repository", "tag", "digest"])
                  .merge(last_digest, on=["repository", "tag", "digest"], validate="one_to_one"))
    images = hub.merge(first_seen, left_on=["repository", "tag", "hub_digest"],
                       right_on=["repository", "tag", "digest"], validate="one_to_one")
    images = images[images["event"].ne("baseline")].copy()
    images["delay_hours"] = (images["observed_at"] - images["hub_pushed_at"]).dt.total_seconds() / 3600
    return images[["repository", "variant", "tag", "event", "hub_pushed_at", "observed_at", "delay_hours"]]
