"""Tests for the parser and the event detection in image_tools.repo_info.

``SAMPLE`` is a small tag file in the same format as repo-info; ``tests/fixtures`` has real ones.
The git functions are tested in test_git_history.py.
"""

from pathlib import Path

import pandas as pd
import pytest

from image_tools import repo_info

AMD64_DIGEST = "sha256:" + "a" * 64
ARM64_DIGEST = "sha256:" + "b" * 64
INDEX_DIGEST = "sha256:" + "c" * 64

SAMPLE = f"""## `python:3.13.1-slim`

```console
$ docker pull python@{INDEX_DIGEST}
```

-	Manifest MIME: `application/vnd.oci.image.index.v1+json`
-	Platforms: 2
	-	linux; amd64
	-	linux; arm64 variant v8

### `python:3.13.1-slim` - linux; amd64

```console
$ docker pull python@{AMD64_DIGEST}
```

-	Total Size: **43.1 MB (43056684 bytes)**
	(compressed transfer size, not on-disk size)

```dockerfile
# Mon, 02 Dec 2024 00:00:00 GMT
RUN # debian.sh --arch 'amd64' out/ 'bookworm' '@1733097600'
# Tue, 03 Dec 2024 21:54:55 GMT
ENV PYTHON_VERSION=3.13.1
# Wed, 04 Dec 2024 01:10:00 GMT
CMD ["python3"]
```

-	Layers:
	-	`sha256:1111111111111111111111111111111111111111111111111111111111111111`  
		Last Modified: Tue, 03 Dec 2024 01:27:13 GMT  
	-	`sha256:2222222222222222222222222222222222222222222222222222222222222222`  
		Last Modified: Wed, 04 Dec 2024 20:43:44 GMT  

### `python:3.13.1-slim` - linux; arm64 variant v8

```console
$ docker pull python@{ARM64_DIGEST}
```

-	Total Size: **41.0 MB (41000000 bytes)**

```dockerfile
# Thu, 05 Dec 2024 00:00:00 GMT
ENV PYTHON_VERSION=3.13.1
```
"""


def test_parse_reads_only_the_amd64_section():
    image = repo_info.parse_tag_file(SAMPLE)
    assert image.digest == AMD64_DIGEST          # not the index digest, not arm64
    assert image.size_bytes == 43056684
    assert image.runtime_version == "3.13.1"


def test_layers_pushed_at_is_newest_layer_in_utc():
    image = repo_info.parse_tag_file(SAMPLE)
    # The Dockerfile dates (up to 4 Dec 01:10) are ignored: they are source dates, not push times.
    assert image.layers_pushed_at == pd.Timestamp("2024-12-04 20:43:44", tz="UTC")


def test_platform_without_layer_list_has_no_push_time():
    image = repo_info.parse_tag_file(SAMPLE, platform="linux; arm64 variant v8")
    assert image.layers_pushed_at is None


def test_other_platform_can_be_selected():
    image = repo_info.parse_tag_file(SAMPLE, platform="linux; arm64 variant v8")
    assert image.digest == ARM64_DIGEST
    assert image.size_bytes == 41000000


def test_missing_platform_returns_none():
    assert repo_info.parse_tag_file(SAMPLE, platform="linux; s390x") is None


def test_corretto_version_is_read_from_arg():
    text = SAMPLE.replace("ENV PYTHON_VERSION=3.13.1", "ARG version=21.0.13.1.2-1")
    assert repo_info.parse_tag_file(text).runtime_version == "21.0.13.1.2-1"


def test_tag_path():
    assert repo_info.tag_path("python", "3.13-slim") == "repos/python/remote/3.13-slim.md"


def test_section_without_digest_is_an_error_not_a_missing_image():
    broken = SAMPLE.replace(f"$ docker pull python@{AMD64_DIGEST}", "$ docker run python")
    with pytest.raises(repo_info.ParseError):
        repo_info.parse_tag_file(broken)


def test_file_in_an_unknown_format_is_an_error():
    with pytest.raises(repo_info.ParseError):
        repo_info.parse_tag_file("# a completely different format")


def test_status_separates_the_reasons_for_missing_data():
    def status(text):
        return repo_info.read_version(text)[0]

    assert status(SAMPLE) == "image"
    assert status(SAMPLE.replace("ENV PYTHON_VERSION=3.13.1", "")) == "no_version"
    assert status(SAMPLE.replace("- linux; amd64\n\n", "- linux; 386\n\n")) == "no_amd64"
    assert status(None) == "removed"


# --- real tag files -------------------------------------------------------------------------

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize("name, version, digest_start", [
    ("python_2024", "3.12.1", "ae1f508f01ac"),
    ("python_2026", "3.12.13", "2d0774766164"),
    ("php_2024", "8.3.1", "9da50bc5c776"),
    ("php_2026", "8.3.31", "f8176fd686ea"),
    ("temurin_2024", "jdk-21.0.1+12", "2d00f6910282"),
    ("temurin_2026", "jdk-21.0.11+10", "17c4317d396d"),
    ("corretto_2024", "21.0.1.12-1", "ce25a3bb3d3d"),
    ("corretto_2026", "21.0.11.10-1", "654f0c967481"),
])
def test_real_files_from_both_ends_of_the_period(name, version, digest_start):
    status, image = repo_info.read_version((FIXTURES / f"{name}.md").read_text(encoding="utf-8"))
    assert status == "image"
    assert image.runtime_version == version
    assert image.digest.startswith(f"sha256:{digest_start}")
    assert image.size_bytes > 1_000_000
    assert image.layers_pushed_at is not None


@pytest.mark.parametrize("name, os_version", [
    ("python_2024", None),           # not recorded at that time
    ("python_2026", "3.23"), ("php_2026", "3.23"), ("temurin_2024", "22.04"), ("temurin_2026", "26.04"),
    ("corretto_2026", None),         # Amazon Linux does not record it
])
def test_operating_system_version(name, os_version):
    text = (FIXTURES / f"{name}.md").read_text(encoding="utf-8")
    assert repo_info.parse_tag_file(text).os_version == os_version


def test_debian_code_name():
    assert repo_info.parse_tag_file(SAMPLE).os_version == "bookworm"


@pytest.mark.parametrize("name", ["not_published", "empty_index"])
def test_real_files_of_tags_without_any_image_yet(name):
    assert repo_info.read_version((FIXTURES / f"{name}.md").read_text(encoding="utf-8")) == ("not_published", None)


def test_reason_of_every_commit():
    other_platform = SAMPLE.replace(ARM64_DIGEST, "sha256:" + "d" * 64)
    layer_time = other_platform.replace("20:43:44 GMT", "21:00:00 GMT")
    build_metadata = layer_time + f"\n### `python:3.13.1-slim` - unknown; unknown\n$ docker pull python@{INDEX_DIGEST}\n"
    new_image = build_metadata.replace(AMD64_DIGEST, "sha256:" + "e" * 64)
    versions = ["**does not exist** (yet?)", SAMPLE, other_platform, layer_time, build_metadata, new_image, None]
    assert repo_info.commit_reasons(versions) == [
        "tag created", "new amd64 image", "only other platforms", "only other details", "only other details",
        "new amd64 image", "tag removed"]


# --- events ---------------------------------------------------------------------------------

def _history(*rows, tag="3.13"):
    """Rows of (digest, version) or (digest, version, baseline); one observation per day."""
    frame = pd.DataFrame([(row + (False,))[:3] for row in rows],
                         columns=["digest", "runtime_version", "baseline"])
    return frame.assign(repository="python", tag=tag,
                        observed_at=pd.date_range("2024-12-04", periods=len(rows), tz="UTC"))


def _events(*rows):
    return repo_info.image_events(_history(*rows))["event"].tolist()


def test_unchanged_digest_is_not_an_event():
    # The second and the fourth commit did not change the amd64 image.
    assert _events(("a", "3.13.1"), ("a", "3.13.1"), ("b", "3.13.1"), ("b", "3.13.1")) \
        == ["first_image", "rebuild"]


def test_new_version_is_not_a_rebuild():
    assert _events(("a", "3.13.1"), ("b", "3.13.2")) == ["first_image", "runtime_update"]


def test_image_that_returns_unchanged_is_not_a_rebuild():
    assert _events(("a", "3.13.1"), (None, None), ("a", "3.13.1")) \
        == ["first_image", "unavailable", "returned"]


def test_image_that_returns_changed_is_compared_with_the_last_image():
    assert _events(("a", "3.13.1"), (None, None), (None, None), ("b", "3.13.1")) \
        == ["first_image", "unavailable", "rebuild"]


def test_planned_tag_has_no_event_until_its_first_image():
    assert _events((None, None), ("a", "3.13.1")) == ["first_image"]


def test_baseline_image_is_not_a_first_image():
    assert _events(("a", "3.13.1", True), ("b", "3.13.1")) == ["baseline", "rebuild"]


def test_missing_version_is_not_guessed():
    assert _events(("a", "3.13.1"), ("b", None), ("c", "3.13.1")) \
        == ["first_image", "unknown_change", "unknown_change"]


def test_events_are_computed_per_tag():
    history = pd.concat([_history(("a", "3.13.1")), _history(("a", "3.13.1"), tag="3.13.1")])
    assert repo_info.image_events(history)["event"].tolist() == ["first_image", "first_image"]
