"""Download the project data and build the processed tables.

Usage (from the repository root):

    python scripts/fetch_data.py releases     # upstream release dates and support dates

Raw responses are saved unchanged in ``data/raw/`` (not in git). The processed tables in
``data/processed/`` are committed, so the notebook runs without downloading anything.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from image_tools import download, releases  # noqa: E402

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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("step", choices=["releases"], help="which data to download")
    args = parser.parse_args()
    {"releases": fetch_releases}[args.step]()


if __name__ == "__main__":
    main()
