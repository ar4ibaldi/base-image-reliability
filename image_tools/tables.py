"""Load the processed tables with the right column types, and check that they were not changed."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd

PROCESSED = Path(__file__).resolve().parents[1] / "data" / "processed"

# Read as text: as numbers, the branch "3.10" would become 3.1 and be mixed up with Python 3.1
_TEXT = ["branch", "version", "runtime_version", "tag", "floating_tag", "os_version"]
_TIME_PREFIXES = ("window_start", "window_end", "gap_start", "gap_end")
_BOOLEAN = ["security", "quick", "active_support"]  # True, False or unknown


def load(name: str, folder: Path = PROCESSED) -> pd.DataFrame:
    """Read ``<name>.csv`` from ``data/processed/``. All times are in UTC."""
    table = pd.read_csv(folder / f"{name}.csv", dtype=dict.fromkeys(_TEXT, str))
    for column in table.columns:
        if column.endswith("_at") or column in _TIME_PREFIXES:
            table[column] = pd.to_datetime(table[column], utc=True, format="ISO8601")
        elif column in _BOOLEAN:
            table[column] = table[column].astype("boolean")
    return table


def verify_checksums(folder: Path = PROCESSED) -> pd.DataFrame:
    """Compare every table built from repo-info with the checksum in ``manifest_history.csv``."""
    manifest = pd.read_csv(folder / "manifest_history.csv")
    manifest["unchanged"] = [hashlib.sha256((folder / name).read_bytes()).hexdigest() == expected
                             for name, expected in zip(manifest["file"], manifest["sha256"])]
    return manifest[["file", "rows", "unchanged"]]
