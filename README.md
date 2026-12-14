# How Reliably Are Container Base Images Maintained?

## *A statistical study of update responsiveness and image freshness in the Docker Official Images for Python, PHP and Java*

Final project for the **Data Science** course (SoftUni, AI & Machine Learning) by Gergana Bogdanova.

> The full report is the notebook [base_image_reliability.ipynb](base_image_reliability.ipynb). The hypotheses were written before the
> analysis. They were revised three times, and every change is documented with its date, its reason and what was already known in [HYPOTHESES.md](HYPOTHESES.md).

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

The goal is a set of evidence-based guidelines for developers: how soon after a release an image can be
expected, how often the variants are rebuilt, and what pinning a tag really means. The guidelines describe maintenance behaviour observed
in a given period. They are not a guarantee that any image is "safe".

## Main results

- **Availability:** half of the Python and PHP images were observed within about 1.2 days after a release. No practically important
  difference was found between Debian, Debian slim and Alpine.
- **Security releases (exploratory):** PHP security releases were more often available by the end of the next day, but the
  difference depends on the chosen limit.
- **Rebuilds:** Debian images get about 0.9 more rebuilds per 30 days than Alpine images. The difference is statistically
  significant, but its practical importance is inconclusive.
- **Pinned versions:** 90 days after a newer version appeared, the old exact-version tag was a median of 91 days staler than the
  floating tag. No further update was observed for any of the 121 old Python and PHP tags.

![Age of the image behind an exact-version tag and its floating tag](figures/06_staleness_over_time.png)

So there is no tag that is right for every service. The notebook compares both strategies and gives questions to decide for each service.

## Research questions

1. **Responsiveness:** after an upstream release, how long does it take until an image containing
   it is available, and does this depend on the variant? Are PHP security releases published faster than regular ones?
2. **Rebuild cadence:** how often are images rebuilt without a runtime change (usually to pick up
   operating system updates), and does this depend on the variant (Debian, slim, Alpine)?
3. **Pinned vs. floating tags:** what happens to a tag that pins an exact version (for example
   `python:3.13.1`) once a newer version is released? How much staler does it become than the floating tag
   (`python:3.13`)?

The formal hypotheses, how each is measured and which test is used are in [HYPOTHESES.md](HYPOTHESES.md).

## Scope

The study covers the **Docker Official Images**, because the public `docker-library/repo-info` repository
gives a consistent historical record of image metadata for all selected repositories (see *Data sources*).

| Language | Repository | Maintainer | Variants studied (`linux/amd64`) |
|---|---|---|---|
| Python | `python` | Docker Official Images team | default (Debian), `slim`, `alpine` |
| PHP | `php` | Docker Official Images team | `cli` on Debian and on Alpine |
| Java | `eclipse-temurin` | Eclipse Adoptium | `21-jre`: JRE on Ubuntu, branches 11, 17, 21 |
| Java | `amazoncorretto` | Amazon | `21-al2023-headless`: headless runtime on Amazon Linux 2023, branches 11, 17, 21 |

Variants are compared statistically within Python and within PHP. Java is a descriptive case study.

**Observation period:** stable patch releases from 1 January 2024 to 31 October 2026, with images observed
until 11 December 2026. The full inclusion criteria are in [HYPOTHESES.md](HYPOTHESES.md).

**Not included, and why:** .NET images (Microsoft Container Registry), Red Hat UBI, Chainguard and
Google distroless images. No equivalent historical data was identified for them within the scope of this
project, so their maintenance over time cannot be measured in the same way.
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
| Docker Hub API | Current state of old tags: did they change after `repo-info` stopped listing them, and how long after the push did `repo-info` record their last image? |
| endoflife.date API | Support and end-of-life dates of runtime branches |

An earlier version of this README stated that the git history of `docker-library/official-images`
records every rebuild. That was wrong: an official image is also rebuilt when its parent image is
updated, without any commit there. This is why `repo-info` is used instead. Its git history also needs
care: a commit is also made when only another platform or only a detail such as a layer time changes, so only changes of the `linux/amd64` image are
counted (for `python:3.13.1-slim`: 49 commits, but only 5 different `linux/amd64` images, which means 4 rebuilds). It is a record of observations, so an
image replaced between two observations is not seen.

## Related work

This project builds on my earlier project for the *Math Concepts for Developers* course, which
forecast the number of published CVEs [(cve-disclosure-forecast)](https://github.com/ar4ibaldi/cve-disclosure-forecast).
That project asked how many vulnerabilities are *disclosed*. This one asks a different question:
how quickly updates reach the images once they are available. Research on *technical lag*, how far
deployed software is behind the newest available versions, is discussed in the notebook.

## How to run

The notebook needs Python 3.12 or newer. It uses only the files in this repository and downloads nothing.

```bash
git clone https://github.com/ar4ibaldi/base-image-reliability.git
cd base-image-reliability
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt      # or requirements-lock.txt for exactly the tested versions

pytest                               # run the tests
jupyter lab base_image_reliability.ipynb
```

The processed tables are part of the repository. To build them again, run the steps in this
order. The last step alone is enough if only the analysis rules change:

```bash
python scripts/fetch_data.py releases   # upstream releases; newer releases are added if it is run later
python scripts/fetch_data.py history    # image history; clones repo-info (about 400 MB)
python scripts/fetch_data.py dockerhub  # current state of old tags; it can change if it is run later
python scripts/fetch_data.py tables     # analysis tables from the files above, without network
```

## Repository structure

```
base-image-reliability/
├── base_image_reliability.ipynb   # Main deliverable: the report (text + math + code)
├── image_tools/                   # Reusable Python code imported by the notebook
├── scripts/fetch_data.py          # Downloads data into data/raw/ and builds data/processed/
├── data/raw/                      # Data exactly as downloaded (not in git)
├── data/processed/                # Tidy tables used by the notebook (snapshot, in git)
├── figures/                       # Charts saved by the notebook
├── tests/                         # pytest tests
├── HYPOTHESES.md                  # Hypotheses and their documented revisions
├── requirements.txt               # Needed packages
├── requirements-lock.txt          # Exact versions of the final test run
└── README.md
```

## License / integrity

All data is public, and all sources are credited in the references section of the notebook.
The project only reads public metadata and public images.
