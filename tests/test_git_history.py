"""Tests for the git functions of image_tools.repo_info, on a small temporary repository.

The repository is cloned with ``--filter=blob:none``, like the real one, so the batched download of
file versions is tested as well. No network access is needed.
"""

import os
import subprocess

import pandas as pd
import pytest

from image_tools import repo_info

SINCE, UNTIL = "2024-01-01T00:00:00Z", "2024-12-31T00:00:00Z"


def _tag_file(digest_char, version="3.12.1"):
    return (f"### `python:x` - linux; amd64\n\n$ docker pull python@sha256:{digest_char * 64}\n"
            f"\nENV PYTHON_VERSION={version}\n")


@pytest.fixture(scope="module")
def clone(tmp_path_factory):
    origin = tmp_path_factory.mktemp("origin")

    def git(*args, date="2023-01-01T00:00:00Z"):
        env = {**os.environ, "GIT_COMMITTER_DATE": date, "GIT_AUTHOR_DATE": date}
        subprocess.run(["git", "-C", str(origin), "-c", "user.name=t", "-c", "user.email=t@example.org",
                        "-c", "commit.gpgsign=false", *args], check=True, capture_output=True, env=env)

    def commit(date, **files):
        for name, text in files.items():
            path = origin / repo_info.tag_path("python", name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.unlink() if text is None else path.write_text(text)
        git("add", "-A")
        git("commit", "-m", date, date=date)

    git("init", "-q")
    git("config", "uploadpack.allowFilter", "true")
    git("config", "uploadpack.allowAnySHA1InWant", "true")
    commit("2023-06-01T00:00:00Z", old=_tag_file("0"), gone=_tag_file("9"))
    commit("2023-07-01T00:00:00Z", old=_tag_file("a"), gone=None, unchanged=_tag_file("f"))
    commit("2024-03-01T00:00:00Z", old=_tag_file("b"), new=_tag_file("c"))
    commit("2024-04-01T00:00:00Z", new=None)
    commit("2024-05-01T00:00:00Z", new=_tag_file("c"))
    (origin / "other.txt").write_text("not a tag file")
    commit("2024-06-15T00:00:00Z")
    commit("2025-06-01T00:00:00Z", old=_tag_file("d"), late=_tag_file("e"))   # after the cutoff

    target = tmp_path_factory.mktemp("clone") / "repo"
    subprocess.run(["git", "clone", "-q", "--filter=blob:none", "--no-checkout", origin.as_uri(),
                    str(target)], check=True, capture_output=True)
    return target


def test_list_tags_includes_unchanged_tags_and_respects_both_limits(clone):
    # "unchanged" has no commit in the period; "gone" was removed before it; "late" came after it
    assert repo_info.list_tags(clone, "python", SINCE, UNTIL) == ["new", "old", "unchanged"]


def test_history_starts_with_the_baseline_and_stops_at_the_cutoff(clone):
    history = repo_info.tag_history(clone, "python", ["old", "unchanged"], SINCE, UNTIL)
    old = history[history["tag"] == "old"]
    assert [digest[7] for digest in old["digest"]] == ["a", "b"]     # not "0" (older), not "d" (later)
    assert old["baseline"].tolist() == [True, False]
    assert old["observed_at"].iloc[0] == pd.Timestamp(SINCE)
    assert history[history["tag"] == "unchanged"]["baseline"].tolist() == [True]


def test_history_ends_at_the_given_commit(clone):
    second_last = repo_info._git(clone, "rev-parse", "HEAD~1").strip()
    tags = repo_info.list_tags(clone, "python", SINCE, "2030-01-01T00:00:00Z", commit=second_last)
    assert "late" not in tags


def test_deleted_and_restored_tag(clone):
    history = repo_info.tag_history(clone, "python", ["new"], SINCE, UNTIL)
    assert history["status"].tolist() == ["image", "removed", "image"]
    assert repo_info.image_events(history)["event"].tolist() == ["first_image", "unavailable", "returned"]


def test_empty_input_gives_empty_output(clone):
    assert repo_info.read_blobs(clone, []) == {}
    assert repo_info.file_changes(clone, [], SINCE, UNTIL).empty       # not the whole repository
    assert repo_info.tag_history(clone, "python", [], SINCE, UNTIL).empty


def test_git_errors_show_the_message_of_git(clone):
    with pytest.raises(RuntimeError, match="does-not-exist"):
        repo_info.list_tags(clone, "python", SINCE, UNTIL, commit="does-not-exist")


def test_gaps_include_the_start_and_the_end_of_the_period(clone):
    gaps = repo_info.observation_gaps(clone, SINCE, UNTIL, min_hours=24 * 50)
    assert gaps["gap_start"].dt.strftime("%Y-%m-%d").tolist() == ["2024-01-01", "2024-05-01"]
    assert gaps["gap_end"].iloc[-1] == pd.Timestamp(UNTIL)


def test_summary_separates_observations_from_rebuilds(clone):
    history = repo_info.tag_history(clone, "python", ["old", "new"], SINCE, UNTIL)
    summary = repo_info.summarise_tags(history, repo_info.image_events(history)).set_index("tag")
    assert summary.loc["old", ["observations", "images", "rebuilds"]].tolist() == [2, 2, 1]
    assert summary.loc["new", ["observations", "images", "rebuilds"]].tolist() == [3, 1, 0]


def test_gap_just_over_the_limit_is_not_lost_by_rounding(clone):
    hours = 59 * 24 + 23 + 58 / 60          # the gap is 60 days: two minutes more than this limit
    gaps = repo_info.observation_gaps(clone, SINCE, UNTIL, min_hours=hours)
    assert pd.Timestamp("2024-03-01", tz="UTC") in gaps["gap_end"].tolist()


def test_commits_that_update_no_tag_file_do_not_end_a_gap(clone):
    # "other" commits only a file outside the tag files in June 2024
    gaps = repo_info.observation_gaps(clone, SINCE, UNTIL, min_hours=24 * 200)
    assert gaps["gap_start"].dt.strftime("%Y-%m-%d").tolist() == ["2024-05-01"]
