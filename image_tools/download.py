"""Download JSON from public APIs, keep the raw responses and record where every file came from.

Every downloaded file is saved unchanged under ``data/raw/`` and described in a manifest
(source URL, retrieval time, SHA-256 of the content, size). The processed tables can therefore be
traced back to the exact responses they were built from, even after the APIs change.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd
import requests

USER_AGENT = "base-image-reliability (course project; public metadata only)"


@dataclass(frozen=True)
class ManifestEntry:
    """Provenance of one downloaded file."""

    source: str        # short name of the source, e.g. "python.org"
    url: str           # full URL including the query string
    path: str          # where the raw response is saved
    retrieved_at: str  # UTC time of the download, ISO 8601
    sha256: str        # hash of the saved bytes
    bytes: int


def make_session() -> requests.Session:
    """HTTP session with a descriptive User-Agent."""
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    return session


def auth_headers(url: str) -> dict[str, str]:
    """Send ``GITHUB_TOKEN`` (if it is set) to the GitHub API, and to no other site."""
    token = os.environ.get("GITHUB_TOKEN")
    if token and urlparse(url).scheme == "https" and urlparse(url).hostname == "api.github.com":
        return {"Authorization": f"Bearer {token}"}
    return {}


def get_json(session: requests.Session, source: str, url: str, path: Path,
             params: dict | None = None, retries: int = 3,
             missing_ok: bool = False) -> tuple[object, ManifestEntry | None]:
    """Download one JSON document, save it to ``path`` and return it with its manifest entry.

    Network errors, "too many requests" (429) and server errors (5xx) are retried a few times with a
    growing pause. Other errors, such as 401, would fail again, so they are raised at once.
    With ``missing_ok=True`` a 404 returns ``(None, None)``, because some paginated APIs (Adoptium)
    answer 404 after the last page.
    """
    for attempt in range(1, retries + 1):
        last_attempt = attempt == retries
        try:
            response = session.get(url, params=params, headers=auth_headers(url), timeout=60)
        except (requests.Timeout, requests.ConnectionError):
            if last_attempt:
                raise
        else:
            if last_attempt or not (response.status_code == 429 or response.status_code >= 500):
                break
        time.sleep(2 ** attempt)
    if response.status_code == 404 and missing_ok:
        return None, None
    response.raise_for_status()

    content = response.content
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    entry = ManifestEntry(
        source=source,
        url=response.url,
        path=str(path),
        retrieved_at=pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"),
        sha256=hashlib.sha256(content).hexdigest(),
        bytes=len(content),
    )
    return json.loads(content), entry


def write_manifest(entries: list[ManifestEntry], path: Path, root: Path) -> pd.DataFrame:
    """Save the manifest as CSV and return it as a table.

    File paths are written relative to ``root`` (the repository), so the committed manifest does not
    contain the folder structure of the computer that downloaded the data.
    """
    manifest = pd.DataFrame([asdict(entry) for entry in entries])
    manifest["path"] = [str(Path(p).resolve().relative_to(root.resolve())) for p in manifest["path"]]
    path.parent.mkdir(parents=True, exist_ok=True)
    manifest.to_csv(path, index=False, lineterminator="\n")
    return manifest
