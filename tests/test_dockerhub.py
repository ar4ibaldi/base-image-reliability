"""Tests for image_tools.dockerhub. Nothing is sent over the network."""

import pandas as pd
import pytest
import requests

from image_tools import dockerhub

AMD64 = {"os": "linux", "architecture": "amd64", "digest": "sha256:a", "last_pushed": "2025-02-04T07:06:24Z"}
ARM64 = {"os": "linux", "architecture": "arm64", "digest": "sha256:b", "last_pushed": "2025-02-04T16:08:34Z"}


def test_only_the_amd64_image_is_used():
    assert dockerhub.parse_tag({"images": [ARM64, AMD64]}) == ("found", "sha256:a", "2025-02-04T07:06:24Z")
    assert dockerhub.parse_tag({"images": [ARM64]}) == ("no_amd64", None, None)
    with pytest.raises(ValueError):
        dockerhub.parse_tag({"images": [AMD64, AMD64]})


def test_every_outcome_is_recorded(tmp_path, monkeypatch):
    answers = {"3.13.1": ({"images": [AMD64]}, "entry"), "gone": (None, None)}

    def fake_get_json(session, source, url, path, **kwargs):
        tag = url.rsplit("/", 1)[1]
        if tag not in answers:
            raise requests.ConnectionError
        return answers[tag]

    monkeypatch.setattr(dockerhub, "get_json", fake_get_json)
    tags = pd.DataFrame({"repository": "python", "tag": ["3.13.1", "gone", "broken"]})
    table, manifest = dockerhub.fetch_tags(None, tags, tmp_path, pause=0)
    assert table["result"].tolist() == ["found", "not_found", "error"]
    assert manifest == ["entry"]


def test_compare_keeps_unknown_apart_from_different():
    outcome = dockerhub.compare(pd.Series(["a", "a", "a", "a"]),
                                pd.Series(["found", "found", "not_found", "error"]),
                                pd.Series(["a", "b", None, None]))
    assert outcome.tolist() == ["same", "different", "not_found", "error"]


def test_push_times_with_different_precision_are_read_as_times(tmp_path):
    path = tmp_path / "hub.csv"
    path.write_text("repository,tag,result,hub_digest,hub_pushed_at\n"
                    "python,3.10,found,a,2025-07-16T00:12:34.846349720Z\n"
                    "python,3.11,found,b,2025-07-16T00:12:35Z\n"
                    "python,3.12,not_found,,\n")
    table = dockerhub.load_tags(path)
    assert table["tag"].tolist() == ["3.10", "3.11", "3.12"]
    assert table["hub_pushed_at"][0] < table["hub_pushed_at"][1]
    assert pd.isna(table["hub_pushed_at"][2])


def test_observation_delay_uses_the_first_observation_of_the_same_image():
    events = pd.DataFrame({
        "repository": "python", "variant": "debian", "kind": "exact",
        "tag": ["3.13.1", "3.13.1", "3.13.2", "3.12.1"], "digest": ["a", "b", "c", "d"],
        "event": ["first_image", "rebuild", "first_image", "baseline"],
        "observed_at": pd.to_datetime(["2024-12-05", "2024-12-25 03:00", "2025-02-05", "2024-01-01"],
                                      utc=True, format="ISO8601")})
    hub = pd.DataFrame({
        "repository": "python", "tag": ["3.13.1", "3.13.2", "3.12.1"], "hub_digest": ["b", "other", "d"],
        "hub_pushed_at": pd.to_datetime(["2024-12-25 01:30", "2025-02-04", "2023-12-20"],
                                        utc=True, format="ISO8601")})
    delay = dockerhub.observation_delay(hub, events)
    assert delay["tag"].tolist() == ["3.13.1"]          # 3.13.2 has another image, 3.12.1 is from the baseline
    assert delay["delay_hours"].tolist() == [1.5]


def test_observation_delay_ignores_a_tag_that_was_set_back_to_an_older_image():
    events = pd.DataFrame({
        "repository": "python", "variant": "debian", "kind": "exact", "tag": "3.13.1", "digest": ["a", "b"],
        "event": ["first_image", "rebuild"],
        "observed_at": pd.to_datetime(["2024-12-05", "2024-12-25"], utc=True)})
    hub = pd.DataFrame({"repository": ["python"], "tag": ["3.13.1"], "hub_digest": ["a"],
                        "hub_pushed_at": pd.to_datetime(["2024-12-04"], utc=True)})
    assert dockerhub.observation_delay(hub, events).empty
