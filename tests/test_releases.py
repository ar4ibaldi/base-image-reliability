"""Tests for image_tools.releases, using small examples in the format of each API."""

import pandas as pd
import pytest

from image_tools import releases


def test_python_keeps_only_published_stable_patch_releases():
    data = [
        {"name": "Python 3.13.1", "release_date": "2024-12-03T19:10:00Z", "pre_release": False,
         "is_published": True},
        {"name": "Python 3.14.0a2", "release_date": "2024-11-19T10:00:00Z", "pre_release": True,
         "is_published": True},
        {"name": "Python 3.13.0rc3", "release_date": "2024-10-01T10:00:00Z", "pre_release": False,
         "is_published": True},  # not marked as pre-release, but not X.Y.Z either
        {"name": "Python install manager 25.0", "release_date": "2025-01-01T10:00:00Z",
         "pre_release": False, "is_published": True},
    ]
    table = releases.parse_python(data)
    assert table["version"].tolist() == ["3.13.1"]
    assert table.loc[0, "branch"] == "3.13"
    assert table.loc[0, "released_at"] == pd.Timestamp("2024-12-03 19:10", tz="UTC")
    assert table.loc[0, "precision"] == "second"
    assert pd.isna(table.loc[0, "security"])


def test_php_reads_date_and_security_tag():
    data = {
        "8.3.14": {"date": "21 Nov 2024", "tags": ["security"]},
        "8.3.13": {"date": "24 Oct 2024", "tags": []},
    }
    table = releases.parse_php(data).set_index("version")
    assert table.loc["8.3.14", "security"] == True  # noqa: E712 (nullable boolean)
    assert table.loc["8.3.13", "security"] == False  # noqa: E712
    assert table.loc["8.3.14", "released_at"] == pd.Timestamp("2024-11-21", tz="UTC")
    assert table.loc["8.3.14", "precision"] == "day"
    assert table.loc["8.3.14", "branch"] == "8.3"


def test_php_release_without_tags_is_unknown_not_false():
    table = releases.parse_php({"8.3.12": {"date": "26 Sep 2024"}})
    assert pd.isna(table.loc[0, "security"])


def test_temurin_branch_from_both_naming_schemes():
    data = [
        {"release_name": "jdk-21.0.13+9", "timestamp": "2026-10-22T08:58:06Z"},
        {"release_name": "jdk8u512-b09", "timestamp": "2026-11-04T12:45:11Z"},
    ]
    table = releases.parse_temurin(data)
    assert table["branch"].tolist() == ["21", "8"]
    # the version key is the release name, as in the image's JAVA_VERSION
    assert table["version"].tolist() == ["jdk-21.0.13+9", "jdk8u512-b09"]


def test_corretto_skips_drafts_and_prereleases():
    data = [
        {"tag_name": "21.0.13.1.2", "published_at": "2026-11-17T20:04:17Z", "draft": False,
         "prerelease": False},
        {"tag_name": "21.0.14.0.1", "published_at": "2026-12-01T00:00:00Z", "draft": False,
         "prerelease": True},
        {"tag_name": "21.0.14.0.2", "published_at": None, "draft": True, "prerelease": False},
    ]
    table = releases.parse_corretto(data, branch=21)
    assert table["version"].tolist() == ["21.0.13.1.2"]
    assert table.loc[0, "branch"] == "21"


@pytest.mark.parametrize("in_image, release", [
    ("11.0.22.7-1", "11.0.22.7.1"),       # until October 2026
    ("21.0.13.1.2-1", "21.0.13.1.2"),     # later
    ("1.8.0_514.b01-1", "8.514.01.1"),    # Corretto 8
])
def test_corretto_version_is_matched_with_the_release_table(in_image, release):
    known = {"11.0.22.7.1", "21.0.13.1.2", "8.514.01.1"}
    assert releases.image_version_key("amazoncorretto", in_image, known) == release


def test_other_repositories_use_the_same_notation_as_the_release():
    assert releases.image_version_key("eclipse-temurin", "jdk-21.0.13+9", {"jdk-21.0.13+9"}) == "jdk-21.0.13+9"
    assert releases.image_version_key("python", "3.13.1", {"3.13.1"}) == "3.13.1"


def test_unmatched_and_ambiguous_versions_are_not_guessed():
    assert releases.image_version_key("python", "3.13.99", {"3.13.1"}) is None
    assert releases.image_version_key("python", None, {"3.13.1"}) is None
    with pytest.raises(ValueError, match="several releases"):
        releases.image_version_key("amazoncorretto", "21.0.5.11-1", {"21.0.5.11", "21.0.5.11.1"})


def test_endoflife_dates_and_boolean_values():
    data = [
        {"cycle": "3.13", "releaseDate": "2024-10-07", "support": "2026-10-01", "eol": "2029-10-31"},
        {"cycle": "21", "releaseDate": "2023-09-19", "support": True, "eol": False, "lts": True},
    ]
    table = releases.parse_endoflife(data, "python")
    assert table.loc[0, "eol"] == pd.Timestamp("2029-10-31")
    assert pd.isna(table.loc[1, "active_support_end"])  # boolean in the source → unknown date
    assert pd.isna(table.loc[1, "eol"])
    assert table.loc[1, "lts"]


def test_csv_round_trip_keeps_branch_as_text(tmp_path):
    table = releases.parse_python([
        {"name": "Python 3.10.14", "release_date": "2024-03-19T22:44:19Z", "pre_release": False},
        {"name": "Python 3.1.5", "release_date": "2012-04-09T00:00:00Z", "pre_release": False},
    ])
    path = tmp_path / "releases.csv"
    table.to_csv(path, index=False)
    loaded = releases.load_releases(path)
    assert loaded["branch"].tolist() == ["3.10", "3.1"]   # not 3.1 and 3.1
    assert loaded["released_at"].dt.tz is not None


def test_duplicate_releases_are_reported_not_dropped():
    table = releases.parse_php({"8.3.14": {"date": "21 Nov 2024", "tags": []}})
    with pytest.raises(ValueError, match="8.3.14"):
        releases.combine_releases([table, table])
