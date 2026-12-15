# Hypotheses

**Fixed on 29 November 2026, before any data was collected.**

> **Revised on 11, 12 and 13 December 2026.** Revisions 1 and 2 were made before any hypothesis was tested. Revision 3 was made after parts of
> the results were known, and says which. The original text below is kept
> unchanged as a record, so it still mentions things that are no longer part of the study, such as .NET images and
> vulnerability scans. **The hypotheses the analysis follows are in
> [Deviations → Revision 1](#revision-1--11-and-12-december-2026),** with one rule about observation gaps changed in
> [Revision 2](#revision-2--12-december-2026), and the role of H1 and H4 changed in [Revision 3](#revision-3--13-december-2026).

These hypotheses, the measures and the tests are written down before the data is seen, so the data
cannot influence what we decide to test. If something has to change later (for example because a
source does not contain the expected field), the original text stays here and the change is recorded
under *Deviations* with the date and the reason.

## Definitions

- **Upstream release:** a new version of the runtime published by its own project, for example
  Python 3.13.9, PHP 8.4.15, .NET 8.0.34 or an OpenJDK update release.
- **Security release:** an upstream release that its project marks as fixing security issues (for
  example the `security` flag and CVE list in the .NET release metadata). This is only used where
  the upstream source marks releases explicitly.
- **Provider:** the organisation that publishes the image (Docker Official Images, Microsoft,
  Amazon, Red Hat, Chainguard, ...). **Variant:** the operating system and flavour of the image
  (Debian, Debian slim, Alpine, Ubuntu chiseled, UBI, distroless, ...).
- **Publication lag** $L$: the time from an upstream release to the first image of a provider that
  contains this version. If no image has appeared by the end of the observation period, $L$ is
  *censored*: we only know that $L$ is longer than the time observed so far.
- **Rebuild:** a new image digest pushed for an existing tag, without a change of the runtime version.
  Rebuilds usually bring operating system updates.
- **Floating tag:** a tag that moves to newer versions, for example `python:3.13`.
  **Pinned tag:** a tag for one exact version, for example `python:3.13.1`.
- **Staleness:** on a given day, the number of days since a tag was last pushed.
- **Fixable vulnerability:** a vulnerability found by the scanner for which a fixed package version
  already exists. Unfixed vulnerabilities are not the provider's delay, so they are counted separately.

## General rules

- Significance level $\alpha = 0.05$. Tests are two-sided unless the hypothesis states a direction.
- The p-values inside each hypothesis are corrected for multiple comparisons with the **Holm** method,
  because several providers are compared at once.
- Every test is reported together with an **effect size** and a confidence interval, because with
  large samples even a small, unimportant difference can be statistically significant.
- Where a test makes distributional assumptions, a **permutation test** is run as well, and both
  results are reported.
- Results are also checked **within subgroups** (per language and per variant), because a pooled
  result can differ from, or even reverse, the results inside the groups.
- The data is observational. Associations are not interpreted as causes.

## H1. Publication lag differs between providers

For the same language, providers differ in how long they take to publish an image after an upstream release.

- $H_0$: the distribution of the publication lag $L$ is the same for all providers of a language.
- $H_1$: at least one provider's distribution is different.
- **Method:** Kaplan–Meier estimates of the share of releases not yet published after $t$ days, per
  provider, and a **log-rank test**. These methods handle censored lags correctly. As a check, a
  **Kruskal–Wallis** test on the releases that were published.

## H2. Security releases are published faster than regular releases

- $H_0$: for a given provider, the lag of security releases is not shorter than the lag of other releases.
- $H_1$: the lag of security releases is shorter (one-sided).
- **Method:** one-sided **Mann–Whitney U** test and a **permutation test** on the difference in
  median lag, per provider. Only for languages whose upstream marks security releases.

## H3. Rebuild cadence differs between providers and variants

- $H_0$: the number of rebuilds per month of a current tag is the same for all providers (and,
  separately, for all variants).
- $H_1$: at least one provider (variant) rebuilds at a different rate.
- **Method:** **Kruskal–Wallis** test, then pairwise **Mann–Whitney U** tests with Holm correction.
  Because some runtimes release more often than others, rebuilds are counted separately from
  runtime version updates.

## H4. Floating tags are fresher than pinned tags

Once a newer version is released, a pinned tag stops being updated, so teams that pin an exact
version stop receiving operating system updates.

- $H_0$: 90 days after a newer patch version is released, the staleness of the pinned tag is not
  greater than the staleness of the floating tag of the same minor version.
- $H_1$: the pinned tag is staler (one-sided).
- **Method:** **Wilcoxon signed-rank** test on the pairs (pinned tag, floating tag of the same
  version and provider), and a paired permutation test.

## H5. Images that are rebuilt more often contain fewer fixable vulnerabilities

This is the validation step: it checks whether the maintenance measures from H1–H4 matter for the
vulnerabilities actually present in images. The word "stable" is deliberately not used, because it
could mean "patched" or "rarely changing", and these point in opposite directions. Frequent
rebuilds also mean more changes for the teams that build on the image. This trade-off is
discussed, not measured.

- $H_0$: there is no negative association between a tag's rebuild cadence (rebuilds in the previous
  90 days) and the number of fixable High/Critical vulnerabilities found in its current image.
- $H_1$: tags that are rebuilt more often contain fewer fixable High/Critical vulnerabilities (one-sided).
- **Method:** a sample of current images is scanned locally with the open-source scanner Trivy.
  **Spearman rank correlation** with a **permutation test**, computed within each variant, because
  minimal variants contain fewer packages and would otherwise distort the result. Larger providers may
  both rebuild more often and have better tooling, so a correlation here does not show that rebuilding
  alone causes fewer vulnerabilities.

## Deviations

### Revision 1 — 11 and 12 December 2026

**This section replaces the hypotheses, definitions and rules above. The analysis follows this section.**

**Reason:** three rounds of methodological review, and a pilot check of which historical data exists.

**What was already known when this was written.** A revision is only credible if it says what had
been seen before it:

- the full change history of **one** tag, `python:3.13.1-slim`, including when its images appeared and when the tag was removed;
- lists of tag names, and the contents of a few single tag files, used to write the parser;
- the upstream release dates, the PHP security labels and the support dates, with their counts per branch;
- the Docker Hub entry of the same pilot tag.

No lags, rebuild rates or staleness values were calculated for the study, and no hypothesis was tested.
The pilot tag stays in the data set, and the analyses that use it are repeated without its release (Python 3.13.1) as a check. Writing hypotheses down first reduces the risk of choosing them to
fit the results; it does not remove it, so the sentence in the original text that the data "cannot
influence what we decide to test" was too strong.

#### What was wrong with the original plan

1. **Wrong source for rebuilds.** The git history of `docker-library/official-images` does not record
   every rebuild: an image is also rebuilt when its parent image changes, without a commit there.
2. **Registries show only the current state.** The first appearance of a tag cannot be recovered from Docker Hub.
3. **Observations are not independent.** One upstream release is seen in several variants, several
   branches are often released on the same day, and images with the same parent are rebuilt together.
4. **"Provider" mixed several things** (runtime vendor, image maintainer, registry), so a difference
   between providers could not be explained. Comparing *variants of the same release* is cleaner.
5. **The Kruskal–Wallis check for H1 was biased,** because it ignored releases that were never published.
6. **Mann–Whitney U does not compare medians** without extra assumptions, so H2 did not say what is estimated.
7. **H4 assumed its own conclusion** ("a pinned tag stops being updated").
8. **H5 is not a validation,** and scanner results are not comparable across Linux distributions.
9. **No practically important difference was defined.**

#### Summary of changes

| | Original | Revised | Role |
|---|---|---|---|
| **Scope** | Python, PHP, Java and .NET images from several providers | **Docker Official Images only:** Python, PHP and Java. .NET, Red Hat and Chainguard images are excluded, because no equivalent historical data was identified for them | — |
| **H1** | Lag differs between providers | Lag differs between **variants of the same release** | Confirmatory (use of the test changed in Revision 3) |
| **H2** | Security releases are faster, all languages | The same, **PHP only** | Exploratory |
| **H3** | Rebuild cadence differs between providers and variants | Observed rebuild rate differs between **variants of the same release** | Confirmatory |
| **H4** | Floating tags are fresher than pinned tags | Superseded exact-version tags are staler than the floating tag, **with verified coverage** | Confirmatory (descriptive since Revision 3) |
| **H5** | More rebuilds, fewer vulnerabilities | **Withdrawn** | — |

#### Study design

| Parameter | Value |
|---|---|
| Upstream releases | 1 January 2024 to 31 October 2026 |
| End of image observation (snapshot) | 11 December 2026 |
| Platform, time zone | `linux/amd64`, UTC |
| Release type | Stable patch releases. No pre-releases and no first release of a branch (`X.Y.0`) |
| H1 follow-up | 30 days. Every release has at least 41 days before the snapshot |
| H4 evaluation | 90 days after the tag is superseded (see *Definitions*). Only tags superseded by 12 September 2026 |
| Significance level | $\alpha = 0.05$ |

**Branches.** A Python or PHP branch is eligible for a release if `repo-info` was listing the floating
tags of that branch, in all compared variants, at the time of the release. Java uses the long-term-support
branches 11, 17 and 21, which both vendors published during the whole period.

**Tags.** Floating tags follow the same pattern without the patch number.

| Repository | Variants | Exact-version tag (example) | Floating tag |
|---|---|---|---|
| `python` | Debian, Debian slim, Alpine | `3.13.1`, `3.13.1-slim`, `3.13.1-alpine` | `3.13`, `3.13-slim`, `3.13-alpine` |
| `php` | Debian, Alpine | `8.3.14-cli`, `8.3.14-cli-alpine` | `8.3-cli`, `8.3-cli-alpine` |
| `eclipse-temurin` | Ubuntu JRE | `21.0.13_9-jre` | `21-jre` |
| `amazoncorretto` | Amazon Linux 2023, headless | `21.0.13-al2023-headless` | `21-al2023-headless` |

The tags without a distribution version (for example `3.13.1`, not `3.13.1-bookworm`) are used because
they exist for the whole period. Their distribution can change when a new Debian, Alpine or Ubuntu
version becomes the default. This is a limitation and is discussed in the notebook.

**Java is a descriptive case study, not a test.** Temurin and Corretto publish separate binaries on
different dates, and each lag is measured from the vendor's *own* binary. It shows how quickly a vendor puts its
own runtime into an image, not which vendor delivers an OpenJDK fix first.

**Sources.**

| Source | Used for |
|---|---|
| python.org, php.net, Adoptium, GitHub releases of Corretto | When a runtime version was released |
| `docker-library/repo-info` git history | When each image was observed, and when a tag was no longer listed |
| Docker Hub API (current state) | Check for H4: did an image change after `repo-info` stopped listing its tag? |
| endoflife.date | Support phase of a branch **on the release date**, not today |

#### Definitions

`repo-info` is a **record of observations, not a complete log of the registry**. An image that was replaced
between two observations is never seen. All measures below are therefore *observed* values. The short
names are used in the notebook with these meanings.

- **Observed image change:** the `linux/amd64` digest of a tag differs from the previous observation.
  Commits are not counted, because a commit is also made when another platform changes. For
  `python:3.13.1-slim` there are 49 commits, but only 5 different `linux/amd64` images: the first one and 4 rebuilds.
- **First-observed availability lag** (short: *lag*) of release $r$ in variant $v$:

  $$L_{r,v} = t_{r,v}^{\text{observed}} - t_{r}^{\text{upstream}}$$

  The first observation is an upper bound for the real publication time. The `Last Modified` time of the newest
  image layer is reported as supplementary information about how loose this bound may be. It is not used in any
  test, because layers can be shared between images and the time may belong to an earlier upload.
  - Image not seen by the snapshot, although `repo-info` was covering the branch: **right-censored**.
  - Branch not eligible: **excluded**.
  - Coverage unknown, or time not recoverable: **missing**, counted and reported. Missing is not the same as
    censored: such a release never gets the value 30 in H1.
  - Negative lags (image observed before the upstream release time) are kept in the data set and described.
- **Waiting time:** $W_{r,v} = \max(0, L_{r,v})$. If the image was there before the release time, a user did not have to wait.
- **Observed rebuild:** an observed image change without a change of the runtime version. It shows
  maintenance *activity*. It does not prove that security updates were installed: the cause can also be
  a changed build configuration.
- **Superseded:** an image with the next patch release of the same branch was **first observed** in the same
  repository and variant. The upstream release date of the next patch is not used.
- **Staleness** $S$ of a tag on a date: days since its last observed image change. If the image never changed, the
  first observation of the tag is used.
- **Gaps:** periods of more than 24 hours without any `repo-info` commit are listed, and results that depend on an
  event inside such a gap are repeated without it. This is only an indicator for the whole repository: a commit
  shows that the bot was running, not that it checked every tag.

#### H1. The availability lag differs between variants of the same release

- $H_0$: for the same upstream release, the lag does not depend on the variant.
- $H_1$: at least one variant differs.
- **Unit:** one upstream release, observed in every variant (a matched block).
- **Measure:** the waiting time capped at 30 days, $Y_{r,v} = \min(W_{r,v}, 30)$. A release that did not appear within
  30 days stays in the data with the value 30. Its mean is the **restricted mean time to
  availability**, which is also the area under the Kaplan–Meier curve up to 30 days:
  $\mathbb{E}[\min(W, 30)] = \int_0^{30} S_W(t) \thinspace dt$, where $S_W(t) = P(W > t)$. This identity needs $W \ge 0$,
  which is why the waiting time is used here and not the signed lag.
- **Test:** Python (three variants): **Friedman** statistic. PHP (two variants): **Wilcoxon signed-rank**
  statistic. The p-values come from the block permutation described under *Statistical rules*.
- **Estimate:** mean paired difference in $Y$, in days, with a confidence interval.
- **Note:** within a release, the upstream date is the same for all variants and cancels out in the
  difference, unless a value was capped at 0 or 30. So the missing time of day at php.net matters little for this test.
- **Descriptive:** Kaplan–Meier curves for every repository, including Java. Repositories are compared
  without a test, because they differ in many ways at once.
- **Practically important difference:** 1 day.

#### H2 (exploratory). PHP security releases become available faster

- $H_0$: the probability of quick availability is not higher for security releases.
- $H_1$: it is higher (one-sided).
- **Data:** patch releases in the `cli` Debian variant only, so no release is counted twice. Only branches in
  **active support** on the release date: a branch in its security-only phase publishes almost only security
  releases (20 of 21 in this period), so there the label and the support phase cannot be separated. A release without a label
  would be *unknown*, not "other" (there are none).
- **Unit:** the **release date**, not the release. PHP publishes several branches on the same day, and on every
  date in this period the branches in active support have the same label. This leaves 37 distinct release-date blocks, 12 of them with security releases.
- **Estimate:** "quick" means observed by the end of the day after the release date (UTC), because php.net
  gives only a date. $\Delta = P(\text{quick} \mid \text{security}) - P(\text{quick} \mid \text{other})$,
  where each date contributes its share of quick releases. Every date has the same weight, so this describes
  a typical release **date**, not a randomly chosen release.
- **Test:** permutation test that shuffles the labels between release dates. It assumes that the dates are
  exchangeable under $H_0$. Dates can still be related over time, which is accepted for an exploratory result.
- With 12 security dates only a large difference can be detected, so the result is reported as a pattern.

#### H3. The observed rebuild rate differs between variants of the same release

- $H_0$: for the same release, the rebuild rate does not depend on the variant.
- $H_1$: at least one variant differs.
- **Measure:** observed rebuilds per 30 days, $R_{r,v} = \dfrac{N_{r,v}}{T_r} \times 30$, for exact-version tags while they are
  the newest patch of their branch. $N$ is the number of observed rebuilds and $T$ the number of days in
  the window **common to all variants**: from the last first observation until the first variant is superseded or removed,
  or until the snapshot (11 December 2026) if neither has happened. Windows shorter than 14 days are excluded, and their number is reported.
- **Weighting:** the mean of the rates gives every release the same weight, so it describes a typical release. As a check, the pooled rate
  $R_v^{\text{pooled}} = 30 \cdot \dfrac{\sum_r N_{r,v}}{\sum_r T_r}$, which describes a typical day of observation, is also reported.
- **Test and estimate:** as in H1 (Friedman for Python, Wilcoxon signed-rank for PHP, block permutation,
  mean paired difference with a confidence interval). Repositories are compared descriptively.
- **Practically important difference:** 1 rebuild per 30 days.

#### H4. Superseded exact-version tags are staler than the floating tag

- **Reference date:** 90 days after the exact-version tag was superseded. **Paired difference:**
  $D_r = S_{\text{exact},r} - S_{\text{floating},r}$.
- $H_0$: the differences $D_r$ are symmetric around zero. $H_1$: they tend to be positive (one-sided).
- **Data:** `python` (Debian) and `php` (`cli`, Debian), one pair per release. Other variants and Java are described.
  The floating tag must still be listed on the reference date.
- **Coverage:** `repo-info` stops listing a tag when it leaves the maintained image definitions, often soon after it is
  superseded. The tag can still be pulled, so "no longer listed" does **not** mean "never changed again".
  Every such tag is therefore compared with its current `linux/amd64` image on Docker Hub:

  | Docker Hub result | Meaning | In the analysis |
  |---|---|---|
  | Same digest as last seen in `repo-info` | Consistent with no later change | Included |
  | Different digest | The tag changed later | Missing, unless the time can be recovered |
  | Tag not found | Cannot be checked | Missing |
  | API error after retries | Cannot be checked | Missing |

  **Assumption:** the same digest does not strictly prove that nothing happened in between. The tag could have been changed and then
  set back to the old image. This is unlikely for a retired tag. The `linux/amd64` push time on Docker Hub is compared as well, where available.
- **Test:** **Wilcoxon signed-rank** statistic with a sign-flip permutation test. The 90-day periods of
  successive releases overlap, so signs are flipped together for all pairs of the same calendar quarter (by date of supersession).
  There are at most 11 quarters, so all $2^{11} = 2048$ sign combinations can be enumerated and the p-value needs no random sampling.
- **Estimates (the main result):** median of $D_r$ in days with a confidence interval, its interquartile range, the share of pairs with
  $D_r > 0$, the share with $D_r > 14$ days, and the share of tags that pass the Docker Hub check. They are given for both
  languages together and for Python and PHP separately (descriptive). The median describes the size of the effect;
  the Wilcoxon test works with signed ranks and does not test the median itself.
- **Expectation:** maintainers remove old patch tags by design, so a positive difference is likely. The main
  result is therefore its **size**, not the p-value. A floating tag becomes fresher through rebuilds and through new
  runtime versions; both are reported.
- **Freshness is not security.** A tag that is 60 days staler did not necessarily have 60 days of unpatched vulnerabilities.
- **Practically important difference:** 14 days.

#### H5. Withdrawn

The revised study measures how images are maintained, not how vulnerable they are. Comparing vulnerabilities
across images would need controls for the Linux distribution, the installed packages and the
coverage of the scanner's database. This is left for future work.

#### Statistical rules

- **Block permutation.** Releases close in time are not independent. For H1 and H3, the variant labels are
  shuffled in the same way for all releases of one calendar month; for H4, the signs are flipped per quarter. These p-values decide. The
  standard Friedman and Wilcoxon p-values, which assume independent releases, are shown for comparison.
- **What these tests assume.** Under $H_0$, the variant labels are exchangeable within a block (H1, H3), and the
  block's differences are as likely to have the opposite sign (H4). Blocks account for *some* of the dependence in time. They do not
  remove it, because neighbouring months and quarters can still be related.
- **Number of permutations.** H4: all sign combinations. H1, H2 and H3: $B = 10{,}000$ random permutations with
  $\hat p = \dfrac{b + 1}{B + 1}$, where $b$ is the number of permutations with a statistic at least as extreme as
  the observed one. The $+1$ counts the observed arrangement itself, so the p-value can never be zero.
- **Confidence intervals** (95 %) come from a bootstrap that resamples the same blocks (months for H1 and H3, quarters for H4, release dates for H2).
  With so few quarters, the interval for H4 is only approximate.
- **Practical importance** is judged with the interval, not only the estimate: the whole interval beyond the threshold means *practically
  important*, the whole interval inside the threshold means *not practically important*, otherwise *inconclusive*.
- **Multiple tests:** Holm correction over the five confirmatory tests: H1 Python, H1 PHP, H3 Python, H3 PHP, H4.
  Pairwise comparisons of the three Python variants are follow-up analyses, made only if the overall test is significant.
  They are corrected separately, also with Holm, and do not count as additional findings.
- Exploratory and descriptive results are labelled as such and not corrected.
- Every test is reported with its effect size, confidence interval and number of observations and blocks.
- A non-significant result is not read as "no difference".
- Random seeds are fixed. The data is observational, so associations are not interpreted as causes.
- **The method is frozen with this revision.** Any later change is added below with its date and reason.
  The rule for *Gaps* was changed in Revision 2, and the role of H1 and H4 in Revision 3.

### Revision 2 — 12 December 2026

**One rule changed: how observation gaps are detected.** The hypotheses, measures and tests are the same.

**Reason.** While the analysis tables were checked, ten retired tags had a different image on Docker Hub than the last one in
`repo-info`, and all ten had been pushed between 15 and 22 July 2025. The cause is an outage: from **13 July to
14 August 2025** (33 days) the bot kept committing other files, but did not update a single tag file. The old rule counted
*any* commit, so it did not see this. Image changes that were found when the bot resumed were recorded on 14 August, not at
their real publication times. Changes in between may have been missed entirely.

**What was already known.** The analysis tables had been built once, and their row counts, the recorded times of the releases
with a lag of more than 30 days, and the events of July and August 2025 had been looked at. No summary of the lags, rates or staleness by variant and no test
had been calculated. The total numbers of rebuilds per variant had been seen earlier, while checking the event table.

**New rule.**

- A **gap** is a period of more than 24 hours in which no tag file of any repository in `repo-info` was updated. Most gaps are quiet
  weekends. As before, results that depend on an event in a gap are repeated without it. A change is recorded shortly *after* a gap,
  so events up to 3 hours after its end are included.
- A gap of more than 7 days is an **outage**. This limit is an operational definition for this study. There is only
  one outage, and any limit between 6 and 32 days would give the same result, because the second-longest gap is 5.7 days. What happened in an outage is *unknown*, so
  by the existing rule "time not recoverable" it is **missing**:
  - H1, H2: releases first observed in the outage: Python 3.13.6, PHP 8.3.24 and 8.4.11, and six Java releases. H2 keeps 36 of its
    37 release dates, and all 12 security dates. A release that was never observed counts as censored only until the outage began,
    and as missing if that was less than 30 days after its release, because an image could have been published and replaced unseen;
  - H3: releases whose window contains a part of the outage, because rebuilds may be unseen;
  - H4: pairs in which the time of supersession, or the last change of one of the tags, cannot be known because of the outage. If the
    outage lies between the last known change of the exact-version tag and the reference date, the pair is used only if Docker Hub still shows the same image.
- The 3 hours are an allowance, not a proven limit. After the outage, the studied tags were updated within 11 seconds.
- The outage affected the common observation mechanism, not a specific variant. The amount of unseen activity can still differ between
  variants, because a variant that is rebuilt more often has more to lose. To avoid this bias, a release is excluded for all variants together in H1 and H3.

### Revision 3 — 13 December 2026

**Two tests cannot do their job with this data.** No hypothesis, measure or data value is changed. What changes is how the results of H1 and H4 are used.

**What was already known.** This revision was made **after** looking at parts of the results, during a review of the finished tables. Known were: in
how many releases the variants of H1 and H3 differ, and for H1 also when; the sign of all differences in H4; the smallest p-values that the planned H1 tests can reach; and for H2 the share of quick releases among all PHP releases
(77 %), but not its split into security and other releases. The size of the differences in H4 was not known.

For H3, the total numbers of rebuilds per variant were known from Revision 2. After this revision, a check of operating system versions also showed the number of rebuilds per
variant, about twice as many for Debian as for Alpine. The paired H3 differences had not been calculated, and no H3 test either. The H3 test was fixed in Revision 1, before any of these numbers were seen, and is not changed.

The changes below only make the claims weaker. None of them can turn a result into a significant one.

**H1: the planned test cannot find a difference.**

- In 68 of 73 Python releases and 92 of 95 PHP releases, all variants were first observed at the **same time**, in the same run of the bot.
- The few releases that differ fall into two calendar months for each language. The block permutation has almost nothing to exchange. Given the observed values, the smallest p-value it can reach is 0.67 for
  Python and 1.0 for PHP. Even with any other values in these two months, the limits would be $1/6$ and $1/2$. So the test could not be significant at $\alpha = 0.05$.
- The planned tests are still calculated and reported, but a non-significant result says **nothing** here. The answer to H1 is the mean paired difference with its
  confidence interval, compared with the 1-day threshold, and the share of releases whose variants were first seen together.
- There are two different limits. The **statistical** one is the small number of blocks with a difference. The **measurement** one is the bot: differences shorter than the interval between two of its runs (a few hours) cannot be
  seen. "First seen together" does not mean "published at the same moment".
- The confidence interval describes differences in the **observed** waiting times. The bootstrap cannot recover differences that the bot did not see, and with so few differing releases the interval can be very narrow. A
  narrow interval is therefore no proof that the images were published at the same time.

**H4: the planned test only confirms a known policy.**

- After a release is superseded, its floating tag moves to the new release, while the old tag is retired and not rebuilt. All 121 old tags had been retired by the
  reference date. None changed after it was superseded, and the floating tag always did.
- So all observed differences $D_r$ are positive, as expected from this policy, and the sign-flip p-value is the smallest possible one, $1/2^{11} = 1/2048$. This was not guaranteed by the method: an old tag could have been rebuilt. But the test adds little to what
  the policy already says. The open questions are how large the difference is and how much it varies.
- H4 therefore becomes **descriptive**. No p-value is used as evidence. The size of the difference with its confidence interval was already named as the main result in Revision 1.

**Multiple tests.** H1 Python, H1 PHP, H3 Python and H3 PHP remain. In the Holm correction, H4 enters with $p = 1$. This is a placeholder for the withdrawn test, not a calculated p-value. So the smallest of the
other p-values is still multiplied by five, as planned, and removing H4 does not make it easier for H3 to be significant.

**Delay of the observations.** Revision 1 announced layer times as supplementary information about this delay. Docker Hub also gives the push time for the last image of each retired tag, which measures the
delay directly. The notebook reports both: the direct measurement for the images that have one, and the layer times for all first images.
