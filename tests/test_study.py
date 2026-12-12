"""Tests for the tag patterns in image_tools.study."""

import pytest

from image_tools import study


@pytest.mark.parametrize("repository, tag, variant, kind, branch", [
    ("python", "3.13.1", "debian", "exact", "3.13"),
    ("python", "3.10-slim", "slim", "floating", "3.10"),
    ("python", "3.13.1-alpine", "alpine", "exact", "3.13"),
    ("php", "8.3.14-cli", "debian", "exact", "8.3"),
    ("php", "8.3-cli-alpine", "alpine", "floating", "8.3"),
    ("eclipse-temurin", "21.0.13.1_2-jre", "ubuntu-jre", "exact", "21"),
    ("eclipse-temurin", "17-jre", "ubuntu-jre", "floating", "17"),
    ("amazoncorretto", "21.0.13-al2023-headless", "al2023-headless", "exact", "21"),
])
def test_studied_tags(repository, tag, variant, kind, branch):
    assert study.classify_tag(repository, tag) == {"variant": variant, "kind": kind, "branch": branch}


@pytest.mark.parametrize("repository, tag", [
    ("python", "3"), ("python", "latest"), ("python", "2.7.18"), ("python", "3.13.1-bookworm"),
    ("python", "3.14.0rc1"), ("python", "3.13.1-alpine3.20"), ("python", "3.13.1-slim-bookworm"),
    ("php", "8.3.14"), ("php", "8.3.14-fpm"), ("php", "8.4.0RC1-cli"),
    ("eclipse-temurin", "8-jre"), ("eclipse-temurin", "21-jre-alpine"), ("amazoncorretto", "21"),
])
def test_other_tags_are_not_studied(repository, tag):
    assert study.classify_tag(repository, tag) is None
