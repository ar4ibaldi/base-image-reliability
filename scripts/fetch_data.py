"""Download the project data and build the processed tables.

Usage (from the repository root):

    python scripts/fetch_data.py releases     # upstream release dates and support dates
    python scripts/fetch_data.py history      # image history from docker-library/repo-info (after releases)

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

from image_tools import download, releases, repo_info, study  # noqa: E402

RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"


def fetch_releases() -> None:
    """Upstream release dates (python.org, php.net, Adoptium, Corretto) and endoflife.date."""
    session = download.make_session()
    release_table, support_table, manifest = releases.fetch_all(session, RAW / "releases")

    PROCESSED.mkdir(parents=True, exist_ok=True)
    release_table.to_csv(PROCESSED / "upstream_releases.csv", index=False)
    support_table.to_csv(PROCESSED / "runtime_support.csv", index=False)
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
                     "size_bytes", "layers_pushed_at", "commit"]]
    tags = pd.concat(tag_tables, ignore_index=True)
    tags = tags[[*tag_columns, *tags.columns.difference(tag_columns, sort=False)]]
    gaps = repo_info.observation_gaps(repo_dir, *limits)

    PROCESSED.mkdir(parents=True, exist_ok=True)
    manifest = []
    for name, table in {"image_events": events, "image_tags": tags, "observation_gaps": gaps}.items():
        path = PROCESSED / f"{name}.csv"
        table.to_csv(path, index=False)
        manifest.append({"file": path.name, "rows": len(table), "source": study.REPO_INFO_URL,
                         "source_commit": study.REPO_INFO_COMMIT,
                         "created_at": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"),
                         "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    pd.DataFrame(manifest).to_csv(PROCESSED / "manifest_history.csv", index=False)
    print(f"total: {len(tags)} tags, {tags['observations'].sum()} observations, {len(events)} events, "
          f"{len(gaps)} gaps of more than 24 hours")


STEPS = {"releases": fetch_releases, "history": fetch_history}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("step", choices=list(STEPS), help="which data to download")
    args = parser.parse_args()
    STEPS[args.step]()


if __name__ == "__main__":
    main()
