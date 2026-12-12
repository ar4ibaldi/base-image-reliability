"""Upstream release dates of the runtimes, and the support dates of their branches.

Each runtime publishes its releases in its own format. This module turns all of them into one table
with the same columns, so they can be joined to the image history:

==================  ============================================================================
column              meaning
==================  ============================================================================
``repository``      the Docker Official Images repository the release is compared with
``language``        Python, PHP or Java
``runtime_distribution``  CPython, PHP, Eclipse Temurin or Amazon Corretto
``branch``          the release branch: ``3.13``, ``8.3``, ``21``, ``8``
``version``         the join key; written exactly as the image records it (see below)
``released_at``     release time in UTC
``precision``       ``"second"`` or ``"day"`` (php.net only gives a date). This is how exact the value is
                    written, not a promise that the release really happened at that second
``security``        ``True``/``False`` where the source marks security releases (PHP), otherwise empty
==================  ============================================================================

The ``version`` key is chosen so that it equals the runtime version stored in the image
(:func:`image_version_key` handles Corretto, where the two notations differ).

The parse functions take already downloaded JSON, so they can be tested without network access.
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
import requests

from image_tools.download import ManifestEntry, get_json

COLUMNS = ["repository", "language", "runtime_distribution", "branch", "version",
           "released_at", "precision", "security", "source"]

# Java: all long-term-support branches are collected. The study itself uses only 11, 17 and 21
# (see HYPOTHESES.md); the selection is made later, when the analysis tables are built.
JAVA_BRANCHES = [8, 11, 17, 21, 25]

PYTHON_URL = "https://www.python.org/api/v2/downloads/release/"
PHP_URL = "https://www.php.net/releases/index.php"
ADOPTIUM_URL = "https://api.adoptium.net/v3/assets/feature_releases/{branch}/ga"
CORRETTO_URL = "https://api.github.com/repos/corretto/corretto-{branch}/releases"
ENDOFLIFE_URL = "https://endoflife.date/api/{product}.json"

ENDOFLIFE_PRODUCTS = {"python": "python", "php": "php",
                      "eclipse-temurin": "eclipse-temurin", "amazoncorretto": "amazon-corretto"}

_PATCH_RE = re.compile(r"^(?P<branch>\d+\.\d+)\.\d+$")                 # 3.13.1, 8.3.12
_TEMURIN_RE = re.compile(r"^jdk-?(?P<branch>\d+)(?:u|\.)")             # jdk-21.0.13+9, jdk8u512-b09
_CORRETTO8_RE = re.compile(r"^1\.8\.0_(?P<update>\d+)\.b(?P<build>\d+)-(?P<revision>\d+)$")  # 1.8.0_514.b01-1


# --------------------------------------------------------------------------------------------
# Parsing (pure functions)
# --------------------------------------------------------------------------------------------

def parse_python(releases: list[dict]) -> pd.DataFrame:
    """python.org API → table. Keeps published stable releases ``X.Y.Z`` (no alphas, betas, RCs)."""
    rows = []
    for release in releases:
        version = release["name"].removeprefix("Python ").strip()
        match = _PATCH_RE.match(version)
        if release.get("pre_release") or not release.get("is_published", True) or not match:
            continue
        rows.append(("python", "Python", "CPython", match["branch"], version,
                     release["release_date"], "second", pd.NA, "python.org"))
    return _frame(rows)


def parse_php(releases: dict[str, dict]) -> pd.DataFrame:
    """php.net releases API → table. php.net gives only the date, and marks security releases.
    A release without a ``tags`` field gets an unknown label, not ``False``."""
    rows = []
    for version, release in releases.items():
        match = _PATCH_RE.match(version)
        if not match:
            continue
        rows.append(("php", "PHP", "PHP", match["branch"], version,
                     pd.to_datetime(release["date"], format="%d %b %Y").tz_localize("UTC"), "day",
                     "security" in release["tags"] if "tags" in release else pd.NA, "php.net"))
    return _frame(rows)


def parse_temurin(assets: list[dict]) -> pd.DataFrame:
    """Adoptium API (GA releases) → table. ``version`` is the release name, e.g. ``jdk-21.0.13+9``,
    which is also the ``JAVA_VERSION`` written in the Temurin images."""
    rows = []
    for asset in assets:
        name = asset["release_name"]
        match = _TEMURIN_RE.match(name)
        if not match:
            continue
        rows.append(("eclipse-temurin", "Java", "Eclipse Temurin", match["branch"], name,
                     asset["timestamp"], "second", pd.NA, "api.adoptium.net"))
    return _frame(rows)


def parse_corretto(releases: list[dict], branch: int) -> pd.DataFrame:
    """GitHub releases of ``corretto/corretto-<branch>`` → table. Drafts and pre-releases are skipped.
    ``version`` is the tag name, e.g. ``21.0.13.1.2`` or ``8.512.09.1``."""
    rows = [("amazoncorretto", "Java", "Amazon Corretto", str(branch), release["tag_name"],
             release["published_at"], "second", pd.NA, "github.com/corretto")
            for release in releases if not release.get("draft") and not release.get("prerelease")]
    return _frame(rows)


def parse_endoflife(cycles: list[dict], repository: str) -> pd.DataFrame:
    """endoflife.date → one row per branch with its release, end-of-support and end-of-life dates.

    ``support`` (end of active support) and ``eol`` can be a date or a boolean; booleans become empty.
    An empty date means *unknown*, so it must not be read as "still supported" or "not supported".
    """
    def as_date(value):
        return pd.Timestamp(value) if isinstance(value, str) else pd.NaT

    return pd.DataFrame([{
        "repository": repository,
        "branch": str(cycle["cycle"]),
        "branch_released": as_date(cycle.get("releaseDate")),
        "active_support_end": as_date(cycle.get("support")),
        "eol": as_date(cycle.get("eol")),
        "lts": bool(cycle.get("lts", False)),
    } for cycle in cycles])


def combine_releases(tables: list[pd.DataFrame]) -> pd.DataFrame:
    """Put the release tables together. Stops if a release occurs twice, instead of silently choosing one:
    ``(repository, version)`` is the key of the later joins and must be unique."""
    releases = pd.concat(tables, ignore_index=True)
    duplicated = releases[releases.duplicated(["repository", "version"], keep=False)]
    if not duplicated.empty:
        raise ValueError(f"duplicate releases:\n{duplicated[['repository', 'version', 'released_at']]}")
    return releases.sort_values(["repository", "released_at"], ignore_index=True)


def image_version_key(repository: str, runtime_version: str | None, known_versions: set[str]) -> str | None:
    """Find the release in ``known_versions`` (release table, same repository) that an image contains.

    Python, PHP and Temurin images record the version exactly as it was released. Corretto images record
    the version of the RPM package, and its notation changed during the observation period:

    * until October 2026 the number after the dash is part of the release: ``11.0.22.7-1`` → ``11.0.22.7.1``
    * later it is only the package revision: ``21.0.13.1.2-1`` → ``21.0.13.1.2``
    * Corretto 8 has its own notation: ``1.8.0_514.b01-1`` → ``8.514.01.1``

    So both spellings are tried, and the release table decides. The result is ``None`` if no release
    matches. If both match, the function stops, because choosing one would be a guess.
    """
    if runtime_version is None or pd.isna(runtime_version):
        return None
    candidates = {runtime_version}
    if repository == "amazoncorretto":
        candidates = {runtime_version.replace("-", "."), re.sub(r"-\d+$", "", runtime_version)}
        java8 = _CORRETTO8_RE.match(runtime_version)
        if java8:
            candidates = {f"8.{java8['update']}.{java8['build']}.{java8['revision']}"}
    matches = candidates & known_versions
    if len(matches) > 1:
        raise ValueError(f"{repository} {runtime_version} matches several releases: {sorted(matches)}")
    return matches.pop() if matches else None


def load_releases(path: Path) -> pd.DataFrame:
    """Read ``upstream_releases.csv``. Branch and version are read as text: as numbers, the
    branch ``3.10`` would become ``3.1`` and collide with Python 3.1."""
    table = pd.read_csv(path, dtype={"branch": str, "version": str}, parse_dates=["released_at"])
    table["security"] = table["security"].astype("boolean")
    return table


def load_support(path: Path) -> pd.DataFrame:
    """Read ``runtime_support.csv`` with the branch as text."""
    return pd.read_csv(path, dtype={"branch": str},
                       parse_dates=["branch_released", "active_support_end", "eol"])


def _frame(rows: list[tuple]) -> pd.DataFrame:
    frame = pd.DataFrame(rows, columns=COLUMNS)
    frame["released_at"] = pd.to_datetime(frame["released_at"], utc=True)
    frame["security"] = frame["security"].astype("boolean")
    return frame


# --------------------------------------------------------------------------------------------
# Downloading
# --------------------------------------------------------------------------------------------

def fetch_all(session: requests.Session, raw_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame,
                                                                  list[ManifestEntry]]:
    """Download all release and support data.

    Returns the release table, the support table and the manifest entries of all raw files.
    """
    manifest: list[ManifestEntry] = []
    tables: list[pd.DataFrame] = []

    data, entry = get_json(session, "python.org", PYTHON_URL, raw_dir / "python_releases.json",
                           params={"is_published": "true"})
    manifest.append(entry)
    tables.append(parse_python(data))

    data, entry = get_json(session, "php.net", PHP_URL, raw_dir / "php_releases.json",
                           params={"json": "", "version": "8", "max": "1000"})
    manifest.append(entry)
    tables.append(parse_php(data))

    for branch in JAVA_BRANCHES:
        page = 0
        while True:  # Adoptium pages through results and answers 404 after the last page
            data, entry = get_json(
                session, "api.adoptium.net", ADOPTIUM_URL.format(branch=branch),
                raw_dir / f"temurin_{branch}_page{page}.json",
                params={"image_type": "jre", "os": "linux", "architecture": "x64",
                        "jvm_impl": "hotspot", "page_size": 20, "page": page, "sort_order": "DESC"},
                missing_ok=True)
            if not data:
                break
            manifest.append(entry)
            tables.append(parse_temurin(data))
            page += 1

        page = 1
        while True:  # a page with fewer than 100 releases is the last one
            data, entry = get_json(session, "github.com/corretto", CORRETTO_URL.format(branch=branch),
                                   raw_dir / f"corretto_{branch}_page{page}.json",
                                   params={"per_page": 100, "page": page})
            manifest.append(entry)
            tables.append(parse_corretto(data, branch))
            if len(data) < 100:
                break
            page += 1

    support_tables = []
    for repository, product in ENDOFLIFE_PRODUCTS.items():
        data, entry = get_json(session, "endoflife.date", ENDOFLIFE_URL.format(product=product),
                               raw_dir / f"endoflife_{product}.json")
        manifest.append(entry)
        support_tables.append(parse_endoflife(data, repository))

    releases = combine_releases(tables)
    return releases, pd.concat(support_tables, ignore_index=True), manifest
