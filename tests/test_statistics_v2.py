"""Bootstrap CIs, paired tests and Holm correction."""

from __future__ import annotations

import math

import pytest

from src.metrics.statistics import (
    bootstrap_ratio_ci,
    bootstrap_rs_ci,
    holm_correction,
    paired_wilcoxon,
)


def test_ratio_ci_contains_point_estimate():
    succ = [3, 5, 0, 4, 2, 5, 1, 3]
    runs = [5] * 8
    lo, hi = bootstrap_ratio_ci(succ, runs, n_boot=1000)
    point = sum(succ) / sum(runs)
    assert lo <= point <= hi
    assert 0.0 <= lo < hi <= 1.0


def test_ratio_ci_degenerate_is_point():
    assert bootstrap_ratio_ci([5, 5, 5], [5, 5, 5], n_boot=200) == (1.0, 1.0)


def test_ratio_ci_undefined_when_no_denominator():
    lo, hi = bootstrap_ratio_ci([0, 0], [0, 0])
    assert math.isnan(lo) and math.isnan(hi)


def test_ratio_ci_is_deterministic_with_seed():
    args = ([1, 2, 3, 0], [3, 3, 3, 3])
    assert bootstrap_ratio_ci(*args, seed=7) == bootstrap_ratio_ci(*args, seed=7)


def test_rs_ci_brackets_one_when_chaos_equals_clean():
    clean_s, clean_n = [4, 3, 5, 2], [5, 5, 5, 5]
    lo, hi = bootstrap_rs_ci(clean_s, clean_n, [[s] for s in clean_s], [[n] for n in clean_n],
                             n_boot=500)
    assert lo == pytest.approx(1.0) and hi == pytest.approx(1.0)


def test_rs_ci_undefined_without_clean_success():
    lo, hi = bootstrap_rs_ci([0, 0], [5, 5], [[1], [1]], [[5], [5]], n_boot=200)
    assert math.isnan(lo) and math.isnan(hi)


def test_paired_wilcoxon_detects_consistent_improvement():
    a = [0.0, 0.2, 0.4, 0.1, 0.3, 0.0, 0.2, 0.5, 0.1, 0.3, 0.2, 0.4]
    b = [x + 0.3 for x in a]
    res = paired_wilcoxon(a, b)
    assert res.n_pairs == 12
    assert res.mean_diff == pytest.approx(0.3)
    assert res.p_value < 0.01
    assert res.ci_diff[0] > 0


def test_paired_wilcoxon_identical_samples():
    res = paired_wilcoxon([0.1, 0.5, 1.0], [0.1, 0.5, 1.0])
    assert res.p_value == 1.0 and res.mean_diff == 0.0


def test_paired_wilcoxon_rejects_unequal_lengths():
    with pytest.raises(ValueError):
        paired_wilcoxon([1.0], [1.0, 2.0])


def test_holm_correction():
    adj = holm_correction([0.01, 0.04, 0.03])
    assert adj == pytest.approx([0.03, 0.06, 0.06])
    assert holm_correction([]) == []
