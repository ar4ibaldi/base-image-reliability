"""Tests for image_tools.download with a fake session, so nothing is sent over the network."""

import hashlib
import json

import pytest
import requests

from image_tools import download


class FakeSession:
    """Returns (or raises) the given outcomes one after another and remembers the headers sent."""

    def __init__(self, *outcomes):
        self.outcomes, self.sent_headers = list(outcomes), []

    def get(self, url, params=None, headers=None, timeout=None):
        self.sent_headers.append(headers)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        response = requests.Response()
        response.status_code, response._content, response.url = outcome, b'{"ok": true}', url
        return response


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(download.time, "sleep", lambda seconds: None)


def _get(session, tmp_path, url="https://example.org/a.json", **kwargs):
    return download.get_json(session, "test", url, tmp_path / "a.json", **kwargs)


def test_github_token_is_sent_only_to_the_github_api(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "secret")
    assert "Authorization" not in download.make_session().headers
    session = FakeSession(200, 200, 200, 200)
    for url in ["https://api.github.com/repos", "https://www.python.org/api", "http://api.github.com/repos",
                "https://api.github.com.example.org/"]:
        _get(session, tmp_path, url)
    assert session.sent_headers == [{"Authorization": "Bearer secret"}, {}, {}, {}]


def test_temporary_problems_are_retried(tmp_path):
    data, _ = _get(FakeSession(requests.Timeout(), 503, 200), tmp_path)
    assert data == {"ok": True}
    data, _ = _get(FakeSession(requests.ConnectionError(), 429, 200), tmp_path)
    assert data == {"ok": True}


def test_gives_up_after_the_last_retry(tmp_path):
    with pytest.raises(requests.Timeout):
        _get(FakeSession(*[requests.Timeout()] * 3), tmp_path)
    with pytest.raises(requests.HTTPError):
        _get(FakeSession(500, 500, 500), tmp_path)


def test_permanent_errors_are_not_retried(tmp_path):
    session = FakeSession(401, 200)
    with pytest.raises(requests.HTTPError):
        _get(session, tmp_path)
    assert len(session.sent_headers) == 1


def test_404_is_allowed_only_on_request(tmp_path):
    assert _get(FakeSession(404), tmp_path, missing_ok=True) == (None, None)
    with pytest.raises(requests.HTTPError):
        _get(FakeSession(404), tmp_path)


def test_manifest_describes_the_saved_file(tmp_path):
    _, entry = _get(FakeSession(200), tmp_path)
    manifest = download.write_manifest([entry], tmp_path / "manifest.csv", tmp_path)
    saved = tmp_path / manifest.loc[0, "path"]
    assert json.loads(saved.read_bytes()) == {"ok": True}
    assert manifest.loc[0, "sha256"] == hashlib.sha256(saved.read_bytes()).hexdigest()
