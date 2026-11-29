# How Reliably Are Container Base Images Maintained?

## *A statistical comparison of Java, .NET, Python and PHP image providers using public release and registry data*

Final project for the **Data Science** course (SoftUni, AI & Machine Learning) by Gergana Bogdanova.

> **Status:** work in progress. The research questions and hypotheses are fixed in
> [HYPOTHESES.md](HYPOTHESES.md) before any data is collected. The analysis notebook, the code and
> the data will be added in later commits.

## Problem

As a DevOps professional, I am often asked which base container image a team should build on. My
developers write Java, .NET, Python and PHP, and for each language there are several providers
of base images: the Docker Official Images, the vendors themselves (Microsoft, Amazon, Red Hat), and
companies that specialise in minimal images. Each provider offers several variants (Debian, Alpine,
Ubuntu, UBI, distroless), and every variant has many tags.

A base image is a dependency like any other. If its provider is slow to publish a new runtime
version, or rarely rebuilds the image when the operating system gets security updates, every
application built on it inherits that delay. The choice is usually made by habit or popularity, not by
evidence about how the provider actually maintains its images.

This project uses **public metadata** to measure that maintenance behaviour:

- when each upstream runtime release (for example Python 3.13.9 or .NET 8.0.34) was published,
- when each provider published an image containing it,
- how often each image tag is rebuilt, and when a tag stops being rebuilt,
- which runtime versions are still supported.

**Vulnerability scans are not the main data source.** No free public source publishes comparable
vulnerability statistics for images from all providers. Each provider reports its own numbers in its
own way. Scans are therefore used only at the end, on a limited sample, to check whether the
maintenance measures agree with the vulnerabilities actually found in the images (hypothesis H5).

The goal is a set of evidence-based guidelines that I can give to developers, and a dashboard that
compares providers for each language. The guidelines describe maintenance behaviour observed
on a given date. They are not a guarantee that any image is "safe".

## Research questions

1. **Responsiveness:** after an upstream release, how long does each provider take to publish an
   image containing it? Are security releases published faster than regular ones?
2. **Rebuild cadence:** how often do providers rebuild their images, and does this depend on the
   provider and on the operating system variant?
3. **Pinned vs. floating tags:** what happens to an image tag that is pinned to an exact version
   (for example `python:3.13.1`) once a newer version is released? Is it still rebuilt?
4. **Validation:** do the providers and tags that score better on maintenance actually contain fewer
   fixable vulnerabilities?
5. **Recommendation:** combining the above, which provider and variant can be recommended for each
   language, and how sensitive is that recommendation to the assumptions behind it?

The formal hypotheses, how each is measured and which test is used are in [HYPOTHESES.md](HYPOTHESES.md).

## Scope

| Language | Candidate providers (the final list is confirmed when the data is collected) |
|---|---|
| Java | Eclipse Temurin and Amazon Corretto (Docker Official Images), Microsoft Build of OpenJDK (MCR), Red Hat UBI OpenJDK, Chainguard |
| .NET | Microsoft (MCR: Debian, Alpine, Ubuntu chiseled, Azure Linux variants), Red Hat UBI .NET, Chainguard |
| Python | Docker Official Image `python` (Debian, slim, Alpine), Red Hat UBI Python, Google distroless, Chainguard |
| PHP | Docker Official Image `php` (CLI, FPM, Apache; Debian, Alpine), Red Hat UBI PHP, Chainguard |

Some providers keep only their latest tags publicly available, for example the free Chainguard
images. For these providers the history cannot be measured, and this is reported as a limitation
rather than hidden.

## Data sources (planned)

All sources are public and free. They come from different organisations and are joined by runtime
version, tag, image digest and date.

| Source | What it gives |
|---|---|
| Upstream release data: python.org, php.net, .NET release metadata, Eclipse Adoptium API | Release dates of each runtime version; whether a release fixes security issues |
| endoflife.date API | Support and end-of-life dates of runtimes and operating systems |
| `docker-library/official-images` (GitHub) | Build definitions of the Docker Official Images; the git history records every rebuild |
| Docker Hub API | Tags, digests, push dates, sizes, architectures |
| Microsoft Container Registry (MCR), Red Hat Container Catalog API | Tags and image creation dates; Red Hat's own freshness grades |
| Trivy (open source, run locally) | Vulnerabilities in a sample of images, for the validation step only |

## Related work

This project builds on my earlier project for the *Math Concepts for Developers* course, which
forecast the number of published CVEs [(cve-disclosure-forecast)](https://github.com/ar4ibaldi/cve-disclosure-forecast).
That project asked how many vulnerabilities are *disclosed*. This one asks a different question:
how quickly image providers *ship* updates once they are available. 

## Repository structure (planned)

```
base-image-reliability/
├── base_image_reliability.ipynb   # Main deliverable: the report (text + math + code)
├── image_tools/                   # Reusable Python code imported by the notebook
├── scripts/fetch_data.py          # Downloads data into data/raw/ and builds data/processed/
├── data/raw/                      # Data exactly as downloaded (not in git)
├── data/processed/                # Tidy tables used by the notebook (snapshot, in git)
├── dashboard/                     # Interactive comparison of providers per language
├── figures/                       # Charts saved by the notebook
├── tests/                         # pytest tests
├── HYPOTHESES.md                  # Hypotheses fixed before data collection
├── requirements.txt
└── README.md
```

## License / integrity

All data is public, and all sources will be credited in the references section of the notebook.
The project only reads public metadata and public images.
