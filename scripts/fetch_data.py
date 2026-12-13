"""Download the project data and build the processed tables.

Usage (from the repository root):

    python scripts/fetch_data.py releases     # upstream release dates and support dates
    python scripts/fetch_data.py history      # image history from docker-library/repo-info (after releases)
    python scripts/fetch_data.py dockerhub    # current state of retired tags on Docker Hub (after history)
    python scripts/fetch_data.py tables       # analysis tables for H1-H4 (after the other steps, no network)

The first run of ``history`` clones repo-info (about 400 MB) and downloads about 20,000 file versions.

Raw responses are saved unchanged in ``data/raw/`` (not in git). The processed tables in
``data/processed/`` are committed, so the notebook runs without downloading anything.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from image_tools import dockerhub, download, prepare, releases, repo_info, study  # noqa: E402

RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"


def fetch_releases() -> None:
    """Upstream release dates (python.org, php.net, Adoptium, Corretto) and endoflife.date."""
    session = download.make_session()
    release_table, support_table, manifest = releases.fetch_all(session, RAW / "releases")

    PROCESSED.mkdir(parents=True, exist_ok=True)
    release_table.to_csv(PROCESSED / "upstream_releases.csv", index=False, lineterminator="\n")
    support_table.to_csv(PROCESSED / "runtime_support.csv", index=False, lineterminator="\n")
    download.write_manifest(manifest, PROCESSED / "manifest_releases.csv", ROOT)

    print(f"{len(release_table)} releases, {len(support_table)} branches, {len(manifest)} raw files")
    print(release_table.groupby("repository").agg(releases=("version", "size"),
                                                  first=("released_at", "min"),
                                                  last=("released_at", "max")))


def fetch_history() -> None:
    """Observed image events of every studied tag, read from the history of repo-info."""
    repo_dir = RAW / "repo-info"
    repo_info.clone(study.REPO_INFO_URL, repo_dir, study.REPO_INFO_COMMIT)
    limits = (study.OBSERVATION_START, study.OBSERVATION_END, study.REPO_INFO_COMMIT)

    release_table = releases.load_releases(PROCESSED / "upstream_releases.csv")

    event_tables, tag_tables = [], []
    for repository in dict.fromkeys(variant.repository for variant in study.VARIANTS):
        groups = {tag: study.classify_tag(repository, tag)
                  for tag in repo_info.list_tags(repo_dir, repository, *limits)}
        groups = {tag: group for tag, group in groups.items() if group}
        history = repo_info.tag_history(repo_dir, repository, list(groups), *limits)
        events = repo_info.image_events(history)
        known_versions = set(release_table.loc[release_table["repository"] == repository, "version"])
        events["version"] = [releases.image_version_key(repository, version, known_versions)
                             for version in events["runtime_version"]]
        in_images = events.dropna(subset="runtime_version").drop_duplicates("runtime_version")
        tags = repo_info.summarise_tags(history, events)
        group_columns = pd.DataFrame.from_dict(groups, orient="index").rename_axis("tag").reset_index()
        event_tables.append(events.merge(group_columns, on="tag", validate="many_to_one"))
        tag_tables.append(tags.merge(group_columns, on="tag", validate="one_to_one"))
        print(f"{repository}: {len(tags)} tags, {len(history)} observations, {len(events)} events; "
              f"{in_images['version'].notna().sum()} of {len(in_images)} versions match a release")

    tag_columns = ["repository", "variant", "kind", "branch", "tag"]
    events = pd.concat(event_tables, ignore_index=True)
    events = events[[*tag_columns, "observed_at", "event", "status", "version", "runtime_version", "digest",
                     "size_bytes", "os_version", "layers_pushed_at", "commit"]]
    tags = pd.concat(tag_tables, ignore_index=True)
    tags = tags[[*tag_columns, *tags.columns.difference(tag_columns, sort=False)]]
    gaps = repo_info.observation_gaps(repo_dir, *limits, min_hours=study.GAP_HOURS)
    exact_hours = (gaps["gap_end"] - gaps["gap_start"]).dt.total_seconds() / 3600  # "hours" is rounded
    gaps["outage"] = exact_hours > study.OUTAGE_HOURS

    PROCESSED.mkdir(parents=True, exist_ok=True)
    # All observations of one tag, to show in the notebook how observations become events
    pilot = repo_info.tag_history(repo_dir, "python", [study.PILOT_TAG], *limits)
    versions = repo_info.file_changes(repo_dir, [repo_info.tag_path("python", study.PILOT_TAG)], *limits)["oid"]
    texts = repo_info.read_blobs(repo_dir, versions.tolist())
    pilot["reason"] = repo_info.commit_reasons([texts.get(oid) for oid in versions])
    pilot = pilot[["tag", "observed_at", "status", "runtime_version", "digest", "reason", "commit"]]

    manifest = []
    for name, table in {"image_events": events, "image_tags": tags, "observation_gaps": gaps,
                        "pilot_observations": pilot}.items():
        path = PROCESSED / f"{name}.csv"
        table.to_csv(path, index=False, lineterminator="\n")
        manifest.append({"file": path.name, "rows": len(table), "source": study.REPO_INFO_URL,
                         "source_commit": study.REPO_INFO_COMMIT,
                         "created_at": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"),
                         "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    pd.DataFrame(manifest).to_csv(PROCESSED / "manifest_history.csv", index=False, lineterminator="\n")
    print(f"total: {len(tags)} tags, {tags['observations'].sum()} observations, {len(events)} events, "
          f"{len(gaps)} gaps of more than {study.GAP_HOURS} hours, {gaps['outage'].sum()} outage")


def fetch_dockerhub() -> None:
    """Current image of every studied exact-version tag that repo-info no longer lists."""
    tags = repo_info.load_history_table(PROCESSED / "image_tags.csv")
    retired = tags[tags["kind"].eq("exact") & tags["last_status"].eq("removed")]
    table, manifest = dockerhub.fetch_tags(download.make_session(), retired, RAW / "dockerhub")
    table.to_csv(PROCESSED / "dockerhub_tags.csv", index=False, lineterminator="\n")
    download.write_manifest(manifest, PROCESSED / "manifest_dockerhub.csv", ROOT)
    print(f"{len(table)} retired tags:", table["result"].value_counts().to_dict())


def build_tables() -> None:
    """Apply the inclusion rules and build one table per hypothesis. Uses only ``data/processed/``."""
    release_table = releases.load_releases(PROCESSED / "upstream_releases.csv")
    support = releases.load_support(PROCESSED / "runtime_support.csv")
    events = repo_info.load_history_table(PROCESSED / "image_events.csv")
    hub = dockerhub.load_tags(PROCESSED / "dockerhub_tags.csv")
    gaps = pd.read_csv(PROCESSED / "observation_gaps.csv", parse_dates=["gap_start", "gap_end"])

    selected = prepare.select_releases(release_table, events)
    tables = {
        "selected_releases": selected,
        "h1_h2_availability": prepare.availability(selected, events, support, gaps),
        "h3_rebuild_rates": prepare.rebuild_rates(selected, events, release_table, gaps),
        "h4_staleness": prepare.staleness(selected, events, release_table, hub, gaps),
    }
    for name, table in tables.items():
        table.to_csv(PROCESSED / f"{name}.csv", index=False, lineterminator="\n")

    pd.set_option("display.width", 200, "display.max_columns", 20)
    print(pd.crosstab(selected["selection"], selected["repository"]), "\n")
    by_variant = ["repository", "variant"]
    print(tables["h1_h2_availability"].groupby([*by_variant, "status"]).size().unstack(fill_value=0), "\n")
    print(tables["h3_rebuild_rates"].groupby(by_variant)["status"].value_counts().unstack(fill_value=0), "\n")
    print(tables["h4_staleness"].groupby(["status", *by_variant]).size().unstack([1, 2], fill_value=0))
    print("\nsame image pushed again after its last known change:", tables["h4_staleness"]["hub_pushed_later"].sum())


STEPS = {"releases": fetch_releases, "history": fetch_history, "dockerhub": fetch_dockerhub,
         "tables": build_tables}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("step", choices=list(STEPS), help="which data to download")
    args = parser.parse_args()
    STEPS[args.step]()


if __name__ == "__main__":
    main()
