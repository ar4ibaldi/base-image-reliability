"""Fixed limits of the study, as written in HYPOTHESES.md (Revision 1).

They are in one place so that every step uses the same values.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# The image history is read from this exact commit of docker-library/repo-info. A date alone would not
# give the same data later, for example if the history of the repository were rewritten.
REPO_INFO_URL = "https://github.com/docker-library/repo-info.git"
REPO_INFO_COMMIT = "f1d6822445735df9b9a94551d6afd9131c47c6b6"

OBSERVATION_START = "2024-01-01T00:00:00Z"
OBSERVATION_END = "2026-12-11T16:46:25Z"  # time of REPO_INFO_COMMIT: the snapshot


@dataclass(frozen=True)
class Variant:
    """One studied image variant: a repository, a name and how its tags are written.

    ``exact`` matches tags of one exact version (``3.13.1-slim``), ``floating`` matches the tag that moves
    with the branch (``3.13-slim``). Both contain the branch as a named group.
    """

    repository: str
    name: str
    exact: str
    floating: str


VARIANTS = [
    Variant("python", "debian", r"(?P<branch>3\.\d+)\.\d+", r"(?P<branch>3\.\d+)"),
    Variant("python", "slim", r"(?P<branch>3\.\d+)\.\d+-slim", r"(?P<branch>3\.\d+)-slim"),
    Variant("python", "alpine", r"(?P<branch>3\.\d+)\.\d+-alpine", r"(?P<branch>3\.\d+)-alpine"),
    Variant("php", "debian", r"(?P<branch>8\.\d+)\.\d+-cli", r"(?P<branch>8\.\d+)-cli"),
    Variant("php", "alpine", r"(?P<branch>8\.\d+)\.\d+-cli-alpine", r"(?P<branch>8\.\d+)-cli-alpine"),
    Variant("eclipse-temurin", "ubuntu-jre", r"(?P<branch>11|17|21)\.[\d.]+_\d+-jre",
            r"(?P<branch>11|17|21)-jre"),
    Variant("amazoncorretto", "al2023-headless", r"(?P<branch>11|17|21)\.[\d.]+-al2023-headless",
            r"(?P<branch>11|17|21)-al2023-headless"),
]


def classify_tag(repository: str, tag: str) -> dict[str, str] | None:
    """Variant, kind (``exact`` or ``floating``) and branch of a tag; ``None`` if it is not studied."""
    for variant in VARIANTS:
        if variant.repository != repository:
            continue
        for kind in ("exact", "floating"):
            match = re.fullmatch(getattr(variant, kind), tag)
            if match:
                return {"variant": variant.name, "kind": kind, "branch": match["branch"]}
    return None
