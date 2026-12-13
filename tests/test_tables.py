"""Tests for image_tools.tables, and checks of the processed tables in the repository."""

import pandas as pd
import pytest

from image_tools import tables


def test_types_survive_the_csv_file(tmp_path):
    (tmp_path / "t.csv").write_text("branch,version,security,released_at,gap_start\n"
                                    "3.10,3.10.1,True,2024-01-01 10:00:00+00:00,2024-01-01 10:00:00.5+00:00\n"
                                    "3.1,3.1.0,,2024-01-02 00:00:00+00:00,\n")
    table = tables.load("t", tmp_path)
    assert table["branch"].tolist() == ["3.10", "3.1"]
    assert table["security"][0] and pd.isna(table["security"][1])      # unknown stays unknown
    assert str(table["released_at"].dt.tz) == str(table["gap_start"].dt.tz) == "UTC"


def test_changed_file_is_detected(tmp_path):
    (tmp_path / "a.csv").write_text("x\n1\n")
    pd.DataFrame({"file": ["a.csv"], "rows": [1], "sha256": ["0" * 64]}).to_csv(
        tmp_path / "manifest_history.csv", index=False)
    assert tables.verify_checksums(tmp_path)["unchanged"].tolist() == [False]


def test_committed_tables_match_their_checksums():
    assert tables.verify_checksums()["unchanged"].all()


@pytest.mark.parametrize("name, key", [
    ("upstream_releases", ["repository", "version"]),
    ("selected_releases", ["repository", "version"]),
    ("h1_h2_availability", ["repository", "variant", "version"]),
    ("h3_rebuild_rates", ["repository", "variant", "version"]),
    ("h4_staleness", ["repository", "variant", "version"]),
])
def test_keys_of_the_committed_tables_are_unique(name, key):
    assert not tables.load(name).duplicated(key).any()
