"""Statistical methods of the study: block permutation tests, block bootstrap and the Holm correction.

Releases that are close in time are not independent, so the unit of resampling is always a **block**
(a calendar month, a quarter or a release date) and never a single release.

In the comparisons within a release, ``blocks`` is a table from :func:`image_tools.prepare.matched_blocks`:
one row per release, one column per variant, and ``release_month``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from itertools import combinations, permutations

import numpy as np
import pandas as pd
from scipy.stats import rankdata

RESAMPLES = 10_000
SEED = 20261215


@dataclass(frozen=True)
class TestResult:
    """Result of a permutation test."""

    statistic: float
    p_value: float
    releases: int
    releases_with_difference: int
    blocks: int


@dataclass(frozen=True)
class Estimate:
    """An estimate with its 95 % confidence interval."""

    value: float
    low: float
    high: float

    def __str__(self) -> str:
        return f"{self.value:.2f} [{self.low:.2f}, {self.high:.2f}]"


# --------------------------------------------------------------------------------------------
# Test statistics
# --------------------------------------------------------------------------------------------

def signed_rank_sum(differences: np.ndarray) -> float:
    """Wilcoxon signed-rank sum: rank the sizes of the differences, then add the ranks with their signs.

    It is close to 0 if positive and negative differences balance each other. Zero differences carry no
    information about the direction and are left out before ranking (Wilcoxon's method).
    """
    differences = differences[differences != 0]
    return float(np.sum(np.sign(differences) * rankdata(np.abs(differences))))


def friedman_statistic(values: np.ndarray) -> float:
    """Friedman statistic with correction for ties: how far are the mean ranks of the variants apart?

    The variants are ranked within each release (row). It is 0 if all values within every release are equal.
    """
    releases, variants = values.shape
    ranks = rankdata(values, axis=1)
    between = releases * np.sum((ranks.mean(axis=0) - (variants + 1) / 2) ** 2)
    within = np.sum((ranks - (variants + 1) / 2) ** 2) / (releases * (variants - 1))
    return float(between / within) if within > 0 else 0.0


# --------------------------------------------------------------------------------------------
# Resampling
# --------------------------------------------------------------------------------------------

def monte_carlo_p_value(observed: float, permuted: np.ndarray) -> float:
    """``(b + 1) / (B + 1)``, where ``b`` counts the permuted statistics at least as large as the observed
    one. The observed arrangement is one of the possible ones, so the p-value is never 0."""
    at_least_as_large = np.sum(permuted >= observed - 1e-9)
    return float((at_least_as_large + 1) / (len(permuted) + 1))


def block_permutation_test(blocks: pd.DataFrame, resamples: int = RESAMPLES, seed: int = SEED) -> TestResult:
    """Do the variants differ within the releases? (two-sided)

    Under the null hypothesis the variant labels are exchangeable. They are shuffled in the same way for all
    releases of one month, so that releases that belong together stay together. Two variants are compared
    with the Wilcoxon signed-rank sum, more variants with the Friedman statistic.
    """
    values = blocks.drop(columns="release_month").to_numpy(dtype=float)
    _, month = np.unique(blocks["release_month"], return_inverse=True)
    if values.shape[1] == 2:
        def statistic(table):
            return abs(signed_rank_sum(table[:, 0] - table[:, 1]))
    else:
        statistic = friedman_statistic

    orders = np.array(list(permutations(range(values.shape[1]))))
    rng = np.random.default_rng(seed)
    permuted = np.empty(resamples)
    for i in range(resamples):
        order_of_month = orders[rng.integers(len(orders), size=month.max() + 1)]
        permuted[i] = statistic(np.take_along_axis(values, order_of_month[month], axis=1))

    observed = statistic(values)
    return TestResult(observed, monte_carlo_p_value(observed, permuted), len(values),
                      int(np.sum(np.ptp(values, axis=1) > 0)), int(month.max() + 1))


def block_bootstrap(values: pd.Series, blocks: pd.Series, estimator: Callable = np.mean,
                    resamples: int = RESAMPLES, seed: int = SEED) -> Estimate:
    """Estimate with a 95 % percentile interval. Whole blocks are drawn with replacement."""
    groups = [group.to_numpy(dtype=float) for _, group in values.groupby(blocks.to_numpy())]
    rng = np.random.default_rng(seed)
    estimates = [estimator(np.concatenate([groups[i] for i in rng.integers(len(groups), size=len(groups))]))
                 for _ in range(resamples)]
    low, high = np.quantile(estimates, [0.025, 0.975])
    return Estimate(float(estimator(values.to_numpy(dtype=float))), float(low), float(high))


def paired_estimates(blocks: pd.DataFrame, threshold: float) -> pd.DataFrame:
    """Mean difference of every pair of variants, with its interval and the decision about its importance."""
    variants = [column for column in blocks.columns if column != "release_month"]
    rows = []
    for first, second in combinations(variants, 2):
        difference = blocks[first] - blocks[second]
        estimate = block_bootstrap(difference, blocks["release_month"])
        rows.append({"comparison": f"{first} − {second}", "mean difference": estimate.value, "low": estimate.low,
                     "high": estimate.high, "same value": f"{(difference == 0).sum()} of {len(difference)}",
                     "importance": practical_importance(estimate, threshold)})
    return pd.DataFrame(rows).set_index("comparison")


def difference_of_groups(values: pd.Series, is_group: pd.Series, resamples: int = RESAMPLES,
                         seed: int = SEED) -> tuple[Estimate, float]:
    """Difference of the means (group − other) of independent units, for H2.

    Returns the estimate with its bootstrap interval and the one-sided p-value of a permutation test that
    shuffles the group labels between the units.
    """
    values, is_group = values.to_numpy(dtype=float), is_group.to_numpy(dtype=bool)
    rng = np.random.default_rng(seed)

    def difference(data, labels):
        return data[labels].mean() - data[~labels].mean()

    observed = difference(values, is_group)
    permuted = np.array([difference(values, rng.permutation(is_group)) for _ in range(resamples)])
    inside, outside = values[is_group], values[~is_group]
    boot = [rng.choice(inside, len(inside)).mean() - rng.choice(outside, len(outside)).mean()
            for _ in range(resamples)]
    low, high = np.quantile(boot, [0.025, 0.975])
    return (Estimate(float(observed), float(low), float(high)), monte_carlo_p_value(observed, permuted))


# --------------------------------------------------------------------------------------------
# Decisions
# --------------------------------------------------------------------------------------------

def holm(p_values: dict[str, float]) -> dict[str, float]:
    """Holm correction: the smallest p-value is multiplied by the number of tests ``m``, the next one by
    ``m − 1`` and so on. A corrected value is never smaller than the one before it, and never above 1."""
    corrected, previous = {}, 0.0
    for position, (name, p_value) in enumerate(sorted(p_values.items(), key=lambda item: item[1])):
        previous = max(previous, min(1.0, p_value * (len(p_values) - position)))
        corrected[name] = previous
    return {name: corrected[name] for name in p_values}


def practical_importance(estimate: Estimate, threshold: float) -> str:
    """Compare the interval with the threshold that was fixed in advance. Only an interval that lies completely
    beyond or completely inside the threshold gives a decision; one that touches it is inconclusive."""
    if estimate.low > threshold or estimate.high < -threshold:
        return "practically important"
    if -threshold < estimate.low and estimate.high < threshold:
        return "not practically important"
    return "inconclusive"
