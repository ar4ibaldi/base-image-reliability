# How Reliably Are Container Base Images Maintained?

## *A statistical study of update responsiveness and image freshness in the Docker Official Images for Python, PHP and Java*

Final project for the **Data Science** course (SoftUni, AI & Machine Learning) by Gergana Bogdanova.

> **Status:** work in progress. The hypotheses were written before any data was collected and revised
> once, also before data collection, after a methodological review. See [HYPOTHESES.md](HYPOTHESES.md).
> The analysis notebook, the code and the data will be added in later commits.

## Problem

As a DevOps professional, I am often asked which base container image a team should build on. My
developers write Java, .NET, Python and PHP, and for each language there are several providers
of base images, each with several variants (Debian, Alpine, Ubuntu, ...) and many tags.

A base image is a dependency like any other. If its maintainer is slow to publish a new runtime
version, or rarely rebuilds the image when the operating system gets security updates, every
application built on it inherits that delay. The choice is usually made by habit or popularity, not by
evidence about how the image is actually maintained.

This project uses **public metadata** to measure that maintenance behaviour:

- when each upstream runtime release (for example Python 3.13.9 or PHP 8.4.15) was published,
- when an image containing it was first observed in the registry,
- how often each image tag is rebuilt, and what happens to a tag that pins an exact version after a newer version is released,
- which runtime versions are still supported.

The goal is a set of evidence-based guidelines for developers: which image variants are updated
quickly, and what pinning a tag really means. The guidelines describe maintenance behaviour observed
in a given period. They are not a guarantee that any image is "safe".

## Research questions

1. **Responsiveness:** after an upstream release, how long does it take until an image containing
   it is available? Are PHP security releases published faster than regular ones?
2. **Rebuild cadence:** how often are images rebuilt without a runtime change (usually to pick up
   operating system updates), and does this depend on the repository and the variant?
3. **Pinned vs. floating tags:** what happens to a tag that pins an exact version (for example
   `python:3.13.1`) once a newer version is released? Does it become staler than the floating tag
   (`python:3.13`)?

The formal hypotheses, how each is measured and which test is used are in [HYPOTHESES.md](HYPOTHESES.md).

## Scope

The study covers the **Docker Official Images**, the only image programme for which a reliable
history of published images is publicly available (see *Data sources*).

| Language | Repository | Maintainer | Variants studied (`linux/amd64`) |
|---|---|---|---|
| Python | `python` | Docker Official Images team | default (Debian), `slim`, `alpine` |
| PHP | `php` | Docker Official Images team | `cli` on Debian and on Alpine |
| Java | `eclipse-temurin` | Eclipse Adoptium | JRE on the default Linux distribution |
| Java | `amazoncorretto` | Amazon | closest JRE equivalent on the default Linux distribution |

**Not included, and why:** .NET images (Microsoft Container Registry), Red Hat UBI, Chainguard and
Google distroless images. Their registries show only the current state of each tag, so their
history, and therefore their maintenance behaviour over time, cannot be measured in the same way.
This is a limitation of the study, discussed in the notebook.

## Data sources

All sources are public and free. They come from different organisations and are joined by runtime
version, tag and date.

| Source | What it gives |
|---|---|
| [`docker-library/repo-info`](https://github.com/docker-library/repo-info) | A bot records the current state of every official image tag in a git repository. Its history shows **when each image digest was observed**, per platform: the record of published images used for lags and rebuilds |
| python.org API | Release dates of Python versions |
| php.net releases API | Release dates of PHP versions, and which releases are security releases |
| Eclipse Adoptium API | Release dates of Temurin binaries |
| GitHub releases of `corretto/corretto-NN` | Release dates of Amazon Corretto binaries |
| endoflife.date API | Support and end-of-life dates of runtime branches |

An earlier version of this README stated that the git history of `docker-library/official-images`
records every rebuild. That was wrong: an official image is also rebuilt when its parent image is
updated, without any commit there. This is why repo-info is used instead. Its git history also needs
care: a commit is made when *any* platform changes, so only changes of the `linux/amd64` image are
counted (for `python:3.13.1-slim`: 49 commits, but only 5 changes of the `linux/amd64` image).

## Related work

This project builds on my earlier project for the *Math Concepts for Developers* course, which
forecast the number of published CVEs [(cve-disclosure-forecast)](https://github.com/ar4ibaldi/cve-disclosure-forecast).
That project asked how many vulnerabilities are *disclosed*. This one asks a different question:
how quickly updates reach the images once they are available. Research on *technical lag*, how far
deployed software is behind the newest available versions, is discussed in the notebook.

## Repository structure (planned)

```
base-image-reliability/
├── base_image_reliability.ipynb   # Main deliverable: the report (text + math + code)
├── image_tools/                   # Reusable Python code imported by the notebook
├── scripts/fetch_data.py          # Downloads data into data/raw/ and builds data/processed/
├── data/raw/                      # Data exactly as downloaded (not in git)
├── data/processed/                # Tidy tables used by the notebook (snapshot, in git)
├── figures/                       # Charts saved by the notebook
├── tests/                         # pytest tests
├── HYPOTHESES.md                  # Hypotheses and their documented revision
├── requirements.txt
└── README.md
```

## License / integrity

All data is public, and all sources will be credited in the references section of the notebook.
The project only reads public metadata and public images.
