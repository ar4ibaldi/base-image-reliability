"""Tests for image_tools.stats: against scipy, against values counted by hand, and on simulated data."""

import numpy as np
import pandas as pd
import pytest
from scipy import stats as scipy_stats

from image_tools import stats


def _blocks(values, months=None, columns=("debian", "slim", "alpine")):
    table = pd.DataFrame(values, columns=list(columns)[:np.shape(values)[1]])
    return table.assign(release_month=months if months is not None else np.arange(len(table)).astype(str))


def test_friedman_statistic_equals_scipy_with_ties():
    values = np.random.default_rng(1).integers(0, 4, size=(30, 3)).astype(float)
    assert stats.friedman_statistic(values) == pytest.approx(scipy_stats.friedmanchisquare(*values.T).statistic)


def test_signed_rank_sum_by_hand_and_against_scipy():
    # sizes 1, 2, 3 have the ranks 1, 2, 3; the zero is left out
    assert stats.signed_rank_sum(np.array([1.0, -2.0, 0.0, 3.0])) == 1 - 2 + 3
    d = np.random.default_rng(2).normal(size=25)
    ranks = len(d) * (len(d) + 1) / 2
    smaller = scipy_stats.wilcoxon(d).statistic          # scipy returns the smaller of the two rank sums
    assert abs(stats.signed_rank_sum(d)) == pytest.approx(ranks - 2 * smaller)


def test_identical_variants_give_statistic_zero_and_p_value_one():
    result = stats.block_permutation_test(_blocks(np.ones((10, 3))), resamples=200)
    assert (result.statistic, result.p_value, result.releases_with_difference) == (0, 1, 0)


def test_p_value_agrees_with_all_sign_combinations():
    # Six releases in six months, all differences positive: only 2 of the 2^6 sign combinations are as extreme
    table = _blocks(np.column_stack([np.arange(1, 7) * 2.0, np.arange(1, 7)]))
    assert stats.block_permutation_test(table, resamples=20_000).p_value == pytest.approx(2 / 64, abs=0.005)


def test_releases_of_one_month_are_shuffled_together():
    # The same differences in only two months: 2 of 4 combinations are as extreme, so p cannot be small
    table = _blocks(np.column_stack([np.arange(1, 7) * 2.0, np.arange(1, 7)]), months=list("aaabbb"))
    result = stats.block_permutation_test(table, resamples=5_000)
    assert result.blocks == 2 and result.p_value == pytest.approx(0.5, abs=0.03)


def test_false_positives_are_rare_if_the_variants_are_equal():
    rng = np.random.default_rng(3)
    p_values = [stats.block_permutation_test(_blocks(rng.normal(size=(20, 3))), resamples=199, seed=i).p_value
                for i in range(200)]
    assert np.mean(np.array(p_values) <= 0.05) <= 0.10


def test_bootstrap_interval_is_wider_if_values_in_a_block_are_the_same():
    values = pd.Series(np.repeat(np.random.default_rng(4).normal(size=10), 10))
    by_block = stats.block_bootstrap(values, pd.Series(np.repeat(np.arange(10), 10)), resamples=2000)
    independent = stats.block_bootstrap(values, pd.Series(np.arange(100)), resamples=2000)
    assert by_block.value == independent.value == pytest.approx(values.mean())
    assert by_block.high - by_block.low > 2 * (independent.high - independent.low)


def test_difference_of_groups_is_one_sided():
    values, security = pd.Series([1.0] * 10 + [0.0] * 10), pd.Series([True] * 10 + [False] * 10)
    estimate, p_value = stats.difference_of_groups(values, security, resamples=2000)
    assert estimate.value == 1 and p_value < 0.01
    assert stats.difference_of_groups(values, ~security, resamples=2000)[1] == 1


def test_holm_by_hand():
    assert stats.holm({"a": 0.01, "b": 0.04, "c": 0.03}) == pytest.approx({"a": 0.03, "b": 0.06, "c": 0.06})
    # The placeholder p = 1 still counts as a test
    assert stats.holm({"a": 0.01, "withdrawn": 1.0}) == pytest.approx({"a": 0.02, "withdrawn": 1.0})


@pytest.mark.parametrize("low, high, decision", [
    (1.2, 3.0, "practically important"), (-3.0, -1.2, "practically important"),
    (-0.2, 0.5, "not practically important"), (0.5, 1.5, "inconclusive"),
    (1.0, 1.3, "inconclusive"), (-0.5, 1.0, "inconclusive"),        # touching the threshold is not enough
])
def test_practical_importance_uses_the_whole_interval(low, high, decision):
    assert stats.practical_importance(stats.Estimate((low + high) / 2, low, high), threshold=1) == decision
