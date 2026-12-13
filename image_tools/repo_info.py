"""Read the history of Docker Official Images from the ``docker-library/repo-info`` repository.

repo-info contains one Markdown file per image tag, for example
``repos/python/remote/3.13-slim.md``. A bot rewrites these files about once an hour with the
current state of each tag in the registry. Each file lists the image digest of every platform, the
Dockerfile instructions with their creation times, the image size and the layers. The git history of
a file is therefore a record of **observations** of a tag: what the registry served at the time of
each commit.

This module has two parts:

1. **Parsing one version of a tag file** (:func:`parse_tag_file`). These are pure functions on text
   and are easy to test.
2. **Walking the git history** of selected tag files (:func:`tag_history`). This needs a local clone of
   repo-info, made with ``git clone --filter=blob:none``: the clone then contains all commits but no file
   contents, and only the file versions we need are downloaded, in batches
   (:func:`fetch_blobs`).

3. **Turning observations into events** (:func:`image_events`): first image, rebuild, new runtime version,
   tag no longer listed.

Only the ``linux/amd64`` platform is used. A commit is also made when only another platform changes, or only a
detail such as the registry time of a layer (see :func:`commit_reasons`), so
counting commits would overstate how often the amd64 image changes.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from pathlib import Path

import pandas as pd

PLATFORM = "linux; amd64"
EMPTY_OID = "0" * 40

# Header of the section for one platform, e.g. "### `python:3.13-slim` - linux; amd64"
_SECTION_RE = re.compile(r"^### `[^`]+` - (?P<platform>.+?)\s*$", re.MULTILINE)
_DIGEST_RE = re.compile(r"^\$ docker pull \S+@(?P<digest>sha256:[0-9a-f]{64})\s*$", re.MULTILINE)
_SIZE_RE = re.compile(r"Total Size: \*\*[^(]*\((?P<bytes>\d+) bytes\)")
# Every layer has the time the registry stored it, e.g. "Last Modified: Tue, 03 Dec 2024 01:27:13 GMT".
# (The dates in the Dockerfile part are NOT build times: the official images use reproducible builds,
# which set those dates to the release date of the sources.)
_LAYER_PUSHED_RE = re.compile(r"Last Modified: (?P<date>[A-Z][a-z]{2}, \d{2} [A-Z][a-z]{2} \d{4} "
                              r"\d{2}:\d{2}:\d{2} GMT)")
# The runtime version as written in the Dockerfile. Python, PHP and Temurin use ENV, Corretto uses ARG.
_VERSION_RE = re.compile(
    r"^(?:ENV (?:PYTHON|PHP|JAVA)_VERSION=(?P<env>\S+)|ARG version=(?P<arg>\S+))\s*$", re.MULTILINE)

# The version of the operating system: Debian code name, Alpine or Ubuntu version. repo-info shows it for Debian
# and Alpine only since the end of 2024, because older images were built in a way that did not record it.
_OS_RE = re.compile(r"debian\.sh --arch '\w+' out/ '(?P<debian>\w+)'|alpine-minirootfs-(?P<alpine>\d+\.\d+)"
                    r"|org\.opencontainers\.image\.version=(?P<ubuntu>\d+\.\d+)")

# A tag without any image yet: either the tag does not exist, or it was just created and is still an
# empty list ("Platforms: 0") to which no platform has been added
_NOT_PUBLISHED_RE = re.compile(r"^(?:\*\*does not exist\*\*|-\s+Platforms: 0\s*$)", re.MULTILINE)


class ParseError(ValueError):
    """A tag file does not have the expected format.

    It is raised instead of returning "no image", because otherwise a change of the file format would
    look like an image that was not available.
    """


@dataclass(frozen=True)
class PlatformImage:
    """The state of one platform of a tag, as recorded in one version of a tag file."""

    digest: str                       # platform-specific image digest (what actually runs)
    size_bytes: int | None            # compressed size
    runtime_version: str | None       # e.g. "3.13.1", "8.3.12", "jdk-21.0.13+9", "21.0.13.1.2-1"
    os_version: str | None            # e.g. "trixie", "3.22", "24.04"
    layers_pushed_at: pd.Timestamp | None  # registry time of the newest layer (UTC)


def platform_section(text: str, platform: str = PLATFORM) -> str | None:
    """Return the part of a tag file that describes one platform, or ``None`` if it is missing.

    A tag file has a ``### ... - <platform>`` section per platform. The section ends where the next
    platform section starts.
    """
    headers = list(_SECTION_RE.finditer(text))
    for i, header in enumerate(headers):
        if header.group("platform") == platform:
            end = headers[i + 1].start() if i + 1 < len(headers) else len(text)
            return text[header.end():end]
    return None


def parse_tag_file(text: str, platform: str = PLATFORM) -> PlatformImage | None:
    """Extract the image of one platform from one version of a repo-info tag file.

    Returns ``None`` if the tag has no image for this platform in this version of the file: the tag is
    not published yet, or it is published only for other platforms. Raises :class:`ParseError` if the file
    cannot be understood.
    """
    if _NOT_PUBLISHED_RE.search(text):
        return None
    if not _SECTION_RE.search(text):
        raise ParseError("no platform sections found")
    section = platform_section(text, platform)
    if section is None:
        return None
    digest = _DIGEST_RE.search(section)
    if digest is None:
        raise ParseError(f"section for {platform!r} has no image digest")

    size = _SIZE_RE.search(section)
    version = _VERSION_RE.search(section)
    os_version = _OS_RE.search(section)
    pushed = [parsedate_to_datetime(m.group("date")) for m in _LAYER_PUSHED_RE.finditer(section)]

    return PlatformImage(
        digest=digest.group("digest"),
        size_bytes=int(size.group("bytes")) if size else None,
        runtime_version=(version.group("env") or version.group("arg")) if version else None,
        os_version=next(filter(None, os_version.groups())) if os_version else None,
        layers_pushed_at=pd.Timestamp(max(pushed)).tz_convert("UTC") if pushed else None,
    )


# --------------------------------------------------------------------------------------------
# Git history
# --------------------------------------------------------------------------------------------

def clone(url: str, repo_dir: Path, commit: str) -> None:
    """Clone repo-info without file contents, unless it is already there, and check that ``commit`` exists."""
    if not repo_dir.exists():
        repo_dir.parent.mkdir(parents=True, exist_ok=True)
        _git(repo_dir.parent, "clone", "-q", "--filter=blob:none", "--no-checkout", url, repo_dir.name)
    _git(repo_dir, "rev-parse", "--verify", f"{commit}^{{commit}}")


def _git(repo_dir: Path, *args: str) -> str:
    """Run a git command in ``repo_dir`` and return its standard output."""
    result = subprocess.run(["git", "-C", str(repo_dir), *args], capture_output=True, text=True,
                            encoding="utf-8")
    if result.returncode != 0:
        raise RuntimeError(f"git {args[0]} failed: {result.stderr.strip()}")
    return result.stdout


def tag_path(repository: str, tag: str) -> str:
    """Path of the file of a tag inside repo-info, e.g. ``repos/python/remote/3.13-slim.md``."""
    return f"repos/{repository}/remote/{tag}.md"


def baseline_files(repo_dir: Path, paths: list[str], since: str, commit: str = "HEAD") -> dict[str, str]:
    """State of the repository just before ``since``: path → object id of every file under ``paths``.

    ``git log --since`` only shows what changed later. A tag that already existed, and perhaps never
    changed again, would be invisible without this baseline.
    """
    baseline = _git(repo_dir, "rev-list", "-1", f"--before={since}", commit).strip()
    if not baseline or not paths:
        return {}
    files = {}
    for line in _git(repo_dir, "ls-tree", "-r", baseline, "--", *paths).splitlines():
        meta, path = line.split("\t", 1)        # "100644 blob <oid>\t<path>"
        files[path] = meta.split(" ")[2]
    return files


def list_tags(repo_dir: Path, repository: str, since: str, until: str, commit: str = "HEAD") -> list[str]:
    """All tags of a repository that were listed at any time between ``since`` and ``until``."""
    prefix = f"repos/{repository}/remote/"
    changed = _git(repo_dir, "log", f"--since={since}", f"--until={until}", "--format=", "--name-only",
                   commit, "--", prefix).splitlines()
    paths = set(changed) | set(baseline_files(repo_dir, [prefix], since, commit))
    return sorted(path[len(prefix):-3] for path in paths
                  if path.startswith(prefix) and path.endswith(".md"))


def file_changes(repo_dir: Path, paths: list[str], since: str, until: str,
                 commit: str = "HEAD") -> pd.DataFrame:
    """Every version of ``paths`` between ``since`` and ``until``: time, path and object id (``oid``).

    The history ends at ``commit``. Files that already existed at ``since`` get one row with that time and
    ``baseline=True``: it describes the state at the start, not something that happened then.

    Uses ``git log --raw``, which lists the object id of each changed file without downloading its
    content. A deleted file has the all-zero object id.
    """
    columns = ["commit", "observed_at", "path", "oid", "baseline"]
    if not paths:  # without paths, git would return the history of the whole repository
        return pd.DataFrame(columns=columns)

    rows = []
    out = _git(repo_dir, "log", "--reverse", f"--since={since}", f"--until={until}", "--raw",
               "--no-abbrev", "--no-renames", "--format=C %H %cI", commit, "--", *paths)
    for line in out.splitlines():
        if line.startswith("C "):
            _, changed_in, committed_at = line.split(" ")
        elif line.startswith(":"):
            # ":100644 100644 <old oid> <new oid> M\t<path>"
            meta, path = line.split("\t", 1)
            rows.append((changed_in, committed_at, path, meta.split(" ")[3], False))
    start = [(None, since, path, oid, True)
             for path, oid in baseline_files(repo_dir, paths, since, commit).items()]

    changes = pd.DataFrame(start + rows, columns=columns)
    changes["observed_at"] = pd.to_datetime(changes["observed_at"], utc=True, format="ISO8601")
    return changes.sort_values(["path", "observed_at"], ignore_index=True, kind="stable")


def fetch_blobs(repo_dir: Path, oids: list[str], batch_size: int = 500) -> None:
    """Download the given file versions into a ``--filter=blob:none`` clone, in batches.

    Without this, git would download every missing file version separately when it is first read,
    which is very slow for thousands of versions.
    """
    oids = sorted(set(oids) - {EMPTY_OID})
    for start in range(0, len(oids), batch_size):
        _git(repo_dir, "-c", "fetch.negotiationAlgorithm=noop", "-c", "maintenance.auto=false",
             "-c", "gc.auto=0", "fetch", "-q", "--no-tags", "--no-write-fetch-head",
             "--filter=blob:none", "origin", *oids[start:start + batch_size])


def read_blobs(repo_dir: Path, oids: list[str]) -> dict[str, str]:
    """Read the contents of the given file versions with a single ``git cat-file --batch`` call."""
    oids = sorted(set(oids) - {EMPTY_OID})
    if not oids:
        return {}
    result = subprocess.run(["git", "-C", str(repo_dir), "cat-file", "--batch"],
                            input="\n".join(oids).encode() + b"\n", capture_output=True, check=True)
    data, pos, blobs = result.stdout, 0, {}
    while pos < len(data):
        # Each object is "<oid> blob <size>\n<content>\n"
        header_end = data.index(b"\n", pos)
        header = data[pos:header_end].decode()
        if header.endswith(" missing"):
            raise RuntimeError(f"file version not found in the repository: {header}")
        oid, _, size = header.split(" ")
        start = header_end + 1
        blobs[oid] = data[start:start + int(size)].decode("utf-8", errors="replace")
        pos = start + int(size) + 1
    return blobs


def tag_history(repo_dir: Path, repository: str, tags: list[str], since: str, until: str,
                commit: str = "HEAD") -> pd.DataFrame:
    """Observations of the ``linux/amd64`` image of each tag over time.

    One row per version of a tag's file. ``observed_at`` is when the bot recorded it. ``status`` says what
    was recorded:

    * ``image``: an amd64 image with its runtime version
    * ``no_version``: an amd64 image, but its runtime version was not found
    * ``not_published``: the tag is planned or just created, but has no image for any platform yet
    * ``no_amd64``: there are images only for other platforms
    * ``removed``: the file was deleted, so the tag is no longer in the image definitions

    ``layers_pushed_at`` (registry time of the newest layer) is supplementary information only, because a
    layer can be shared with an older image.
    """
    # Reading the whole folder and then selecting is much faster than giving git hundreds of paths.
    changes = file_changes(repo_dir, [f"repos/{repository}/remote/"], since, until, commit)
    changes = changes[changes["path"].isin([tag_path(repository, tag) for tag in tags])]

    # Download and parse in batches: all versions together would need more than 1 GB of memory.
    paths = changes.drop_duplicates("oid").set_index("oid")["path"].drop(EMPTY_OID, errors="ignore")
    versions = {EMPTY_OID: ("removed", None)}
    for start in range(0, len(paths), 500):
        batch = paths.index[start:start + 500].tolist()
        fetch_blobs(repo_dir, batch)
        for oid, text in read_blobs(repo_dir, batch).items():
            versions[oid] = read_version(text, paths[oid])

    rows = []
    for change in changes.itertuples(index=False):
        status, image = versions[change.oid]
        rows.append({
            "repository": repository,
            "tag": change.path.rsplit("/", 1)[1][:-3],
            "observed_at": change.observed_at,
            "baseline": change.baseline,
            "status": status,
            "digest": image.digest if image else None,
            "size_bytes": image.size_bytes if image else None,
            "runtime_version": image.runtime_version if image else None,
            "os_version": image.os_version if image else None,
            "layers_pushed_at": image.layers_pushed_at if image else None,
            "commit": change.commit,
        })
    return pd.DataFrame(rows, columns=["repository", "tag", "observed_at", "baseline", "status", "digest",
                                       "size_bytes", "runtime_version", "os_version",
                                       "layers_pushed_at", "commit"])


def read_version(text: str | None, path: str = "") -> tuple[str, PlatformImage | None]:
    """Status (see :func:`tag_history`) and amd64 image of one file version; ``None`` = deleted file."""
    if text is None:
        return "removed", None
    try:
        image = parse_tag_file(text)
    except ParseError as error:
        raise ParseError(f"{path}: {error}") from error
    if image is None:
        return ("not_published" if _NOT_PUBLISHED_RE.search(text) else "no_amd64"), None
    return ("image" if image.runtime_version else "no_version"), image


def observation_gaps(repo_dir: Path, since: str, until: str, commit: str = "HEAD",
                     min_hours: float = 24) -> pd.DataFrame:
    """Periods longer than ``min_hours`` in which no tag file of **any** repository was updated.

    Counting all commits is not enough: in July and August 2025 the bot kept committing other files, but did
    not update a single tag file for 33 days. Most short gaps are quiet weekends without new images.

    A change that happened during a gap is recorded at ``gap_end``, when the bot runs again.
    This is an indicator only: an update shows that the bot was running, not that it checked every tag.
    """
    out = _git(repo_dir, "log", f"--since={since}", f"--until={until}", "--format=%cI", commit,
               "--", ":(glob)repos/*/remote/*.md")
    times = pd.to_datetime([since, *out.split(), until], utc=True, format="ISO8601").sort_values()
    gaps = pd.DataFrame({"gap_start": times[:-1], "gap_end": times[1:]})
    gaps["hours"] = (gaps["gap_end"] - gaps["gap_start"]).dt.total_seconds() / 3600
    # Round only after filtering: a gap of 24 hours and 2 minutes must not become 24.0 and disappear.
    return gaps[gaps["hours"] > min_hours].round({"hours": 2}).reset_index(drop=True)


def platform_digests(text: str) -> dict[str, str]:
    """Digest of every platform in one version of a tag file. Build metadata, which repo-info lists as the
    platform ``unknown``, is not an image and is left out."""
    digests = {}
    for header in _SECTION_RE.finditer(text):
        digest = _DIGEST_RE.search(text, header.end())
        if digest and not header["platform"].startswith("unknown"):
            digests[header["platform"]] = digest["digest"]
    return digests


def commit_reasons(texts: list[str | None]) -> list[str]:
    """Why was each version of a tag file committed? ``texts`` are its versions in order, ``None`` = deleted."""
    reasons, previous = [], None
    for text in texts:
        current = platform_digests(text) if text is not None else None
        if current is None:
            reasons.append("tag removed")
        elif previous is None:
            reasons.append("tag created")
        elif current.get(PLATFORM) != previous.get(PLATFORM):
            reasons.append("new amd64 image")
        elif current != previous:
            reasons.append("only other platforms")
        else:
            reasons.append("only other details")
        previous = current
    return reasons


# --------------------------------------------------------------------------------------------
# From observations to events
# --------------------------------------------------------------------------------------------

def image_events(history: pd.DataFrame) -> pd.DataFrame:
    """Keep only the observations where something happened to the amd64 image, and say what.

    Each image is compared with the **previous image of the same tag**, even if the tag was not
    available in between. So an image that disappears and comes back unchanged is not a rebuild.

    The new column ``event`` is one of:

    * ``baseline``: the image that already existed at the start of the observation period. Its time is the
      start of the period, not the time of its last change
    * ``first_image``: the first image observed for the tag
    * ``rebuild``: a different image with the same runtime version
    * ``runtime_update``: a different image with another runtime version (floating tags)
    * ``unknown_change``: a different image, but a runtime version is missing
    * ``unavailable``: the tag was removed, or has no amd64 image any more
    * ``returned``: the same image as before, after it was unavailable

    Commits that did not change the amd64 image, and planned tags without an image, are dropped.
    """
    history = history.sort_values(["repository", "tag", "observed_at"], ignore_index=True, kind="stable")
    tag = [history["repository"], history["tag"]]
    has_image = history["digest"].notna()

    # The last image and the last runtime version seen before each row (gaps are skipped)
    last_digest = history["digest"].groupby(tag).ffill().groupby(tag).shift()
    last_version = (history["runtime_version"].where(~has_image, history["runtime_version"].fillna("?"))
                    .groupby(tag).ffill().groupby(tag).shift())
    had_image = has_image.groupby(tag).shift(fill_value=False)

    same_digest = history["digest"].eq(last_digest)
    same_version = history["runtime_version"].eq(last_version)
    version_unknown = history["runtime_version"].isna() | last_version.eq("?")

    event = pd.Series(pd.NA, index=history.index, dtype="object")
    event[has_image & ~same_digest & same_version] = "rebuild"
    event[has_image & ~same_digest & ~same_version] = "runtime_update"
    event[has_image & ~same_digest & version_unknown] = "unknown_change"
    event[has_image & last_digest.isna()] = "first_image"
    event[has_image & history["baseline"]] = "baseline"
    event[has_image & same_digest & ~had_image] = "returned"
    event[~has_image & had_image] = "unavailable"
    return history.assign(event=event)[event.notna()].reset_index(drop=True)


def summarise_tags(history: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """One row per tag: how many observations it has, and how many of them were real image events.

    This shows why commits must not be counted as rebuilds. An exact-version tag and its floating tag
    point to the same image, so adding up both kinds of tags counts every rebuild twice.
    """
    key = ["repository", "tag"]
    summary = history.groupby(key).agg(
        observations=("status", "size"),
        images=("digest", "nunique"),
        first_observed_at=("observed_at", "min"),
        last_observed_at=("observed_at", "max"),
        last_status=("status", "last"),
        no_version=("status", lambda status: status.eq("no_version").sum()),
    )
    rebuilds = events[events["event"] == "rebuild"].groupby(key).size()
    summary["rebuilds"] = rebuilds.reindex(summary.index, fill_value=0)
    return summary.reset_index()


def load_history_table(path: Path) -> pd.DataFrame:
    """Read ``image_events.csv`` or ``image_tags.csv``. Tags, branches and versions are read as text: as
    numbers, the tag ``3.10`` would become ``3.1``."""
    text = dict.fromkeys(["tag", "branch", "runtime_version", "version", "os_version"], str)
    table = pd.read_csv(path, dtype=text)
    for column in table.columns[table.columns.str.endswith("_at")]:
        table[column] = pd.to_datetime(table[column], utc=True, format="ISO8601")
    return table
