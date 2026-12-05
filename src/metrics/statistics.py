"""
Statistical computation utilities for DesktopAgentBench.

Provides mean, standard deviation, and confidence interval calculations
for benchmark metrics across repetitions.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import stats as scipy_stats


@dataclass
class StatsSummary:
    """Statistical summary for a metric across repetitions."""
    mean: float
    std: float
    ci_lower: float
    ci_upper: float
    n: int
    confidence: float
    min_val: float
    max_val: float
    median: float


def compute_statistics(
    values: list[float],
    confidence: float = 0.95,
) -> StatsSummary:
    """
    Compute descriptive statistics and confidence intervals.

    Uses Student's t-distribution for CI calculation, appropriate
    for small sample sizes typical of benchmark repetitions (N=5-10).

    Args:
        values: List of metric values across repetitions.
        confidence: Confidence level for CI (e.g., 0.95 for 95% CI).

    Returns:
        StatsSummary with mean, std, CI, and descriptive stats.
    """
    arr = np.array(values, dtype=np.float64)
    n = len(arr)

    if n == 0:
        return StatsSummary(
            mean=0.0, std=0.0, ci_lower=0.0, ci_upper=0.0,
            n=0, confidence=confidence, min_val=0.0, max_val=0.0, median=0.0,
        )

    mean = float(np.mean(arr))
    median = float(np.median(arr))
    min_val = float(np.min(arr))
    max_val = float(np.max(arr))

    if n == 1:
        return StatsSummary(
            mean=mean, std=0.0, ci_lower=mean, ci_upper=mean,
            n=1, confidence=confidence, min_val=min_val, max_val=max_val, median=median,
        )

    std = float(np.std(arr, ddof=1))  # sample std (Bessel's correction)
    se = std / np.sqrt(n)

    # Student's t CI (degenerate when every value is identical)
    if se == 0:
        ci = (mean, mean)
    else:
        ci = scipy_stats.t.interval(confidence, df=n - 1, loc=mean, scale=se)

    return StatsSummary(
        mean=round(mean, 6),
        std=round(std, 6),
        ci_lower=round(float(ci[0]), 6),
        ci_upper=round(float(ci[1]), 6),
        n=n,
        confidence=confidence,
        min_val=round(min_val, 6),
        max_val=round(max_val, 6),
        median=round(median, 6),
    )


def compute_effect_size(
    control: list[float],
    treatment: list[float],
) -> float:
    """
    Compute Cohen's d effect size between control and treatment groups.

    Useful for quantifying the magnitude of performance degradation
    between clean and chaos runs.
    """
    c = np.array(control, dtype=np.float64)
    t = np.array(treatment, dtype=np.float64)

    n_c, n_t = len(c), len(t)
    if n_c < 2 or n_t < 2:
        return 0.0

    mean_c, mean_t = np.mean(c), np.mean(t)
    std_c, std_t = np.std(c, ddof=1), np.std(t, ddof=1)

    # Pooled standard deviation
    pooled_std = np.sqrt(
        ((n_c - 1) * std_c**2 + (n_t - 1) * std_t**2) / (n_c + n_t - 2)
    )

    if pooled_std == 0:
        return 0.0

    return float((mean_t - mean_c) / pooled_std)


def pass_at_k(successes: list[bool], k: int) -> float:
    """
    Compute pass@k: probability of at least one success in k attempts.

    Useful complement to TSR for evaluating consistency.
    """
    n = len(successes)
    c = sum(successes)  # total successes

    if n < k:
        return float(c > 0)

    # Unbiased estimator: 1 - C(n-c, k) / C(n, k)
    from math import comb
    if comb(n, k) == 0:
        return 0.0

    return 1.0 - comb(n - c, k) / comb(n, k)


# ---------------------------------------------------------------------------
# Task-clustered bootstrap and paired comparisons (metrics v2)
# ---------------------------------------------------------------------------
#
# Runs of the same task are not independent (same app, same instructions), so
# confidence intervals resample *tasks* with replacement and recompute the
# pooled metric. This is a percentile cluster bootstrap.

DEFAULT_BOOTSTRAP_SAMPLES = 2000


def _task_weights(n_tasks: int, n_boot: int, rng: np.random.Generator) -> np.ndarray:
    """(n_boot, n_tasks) matrix of how often each task is drawn per resample."""
    idx = rng.integers(0, n_tasks, size=(n_boot, n_tasks))
    weights = np.zeros((n_boot, n_tasks), dtype=np.float64)
    rows = np.repeat(np.arange(n_boot), n_tasks)
    np.add.at(weights, (rows, idx.ravel()), 1.0)
    return weights


def _percentile_ci(samples: np.ndarray, confidence: float) -> tuple[float, float]:
    samples = samples[~np.isnan(samples)]
    if samples.size == 0:
        return (float("nan"), float("nan"))
    alpha = (1.0 - confidence) / 2.0
    lo, hi = np.quantile(samples, [alpha, 1.0 - alpha])
    return (round(float(lo), 4), round(float(hi), 4))


def bootstrap_ratio_ci(
    numerators: list[float],
    denominators: list[float],
    confidence: float = 0.95,
    n_boot: int = DEFAULT_BOOTSTRAP_SAMPLES,
    seed: int | None = 0,
) -> tuple[float, float]:
    """
    Task-clustered percentile bootstrap CI for a pooled ratio sum(num)/sum(den).

    Each list has one entry per task (e.g. successes and runs for TSR,
    recovered and disrupted runs for RR). Resamples where the denominator is 0
    are dropped. Returns (nan, nan) when no task has a positive denominator.
    """
    num = np.asarray(numerators, dtype=np.float64)
    den = np.asarray(denominators, dtype=np.float64)
    if num.size == 0 or den.sum() <= 0:
        return (float("nan"), float("nan"))
    w = _task_weights(num.size, n_boot, np.random.default_rng(seed))
    tot_den = w @ den
    with np.errstate(invalid="ignore", divide="ignore"):
        ratios = np.where(tot_den > 0, (w @ num) / tot_den, np.nan)
    return _percentile_ci(ratios, confidence)


def bootstrap_rs_ci(
    clean_succ: list[float],
    clean_n: list[float],
    chaos_succ: list[list[float]],
    chaos_n: list[list[float]],
    confidence: float = 0.95,
    n_boot: int = DEFAULT_BOOTSTRAP_SAMPLES,
    seed: int | None = 0,
) -> tuple[float, float]:
    """
    Task-clustered bootstrap CI for matched-task RS (see MetricCalculator._compute_rs).

    clean_succ/clean_n: per task. chaos_succ/chaos_n: per task, per chaos variant
    (0 runs where the task has no runs under that variant). In each resample,
    RS_v = TSR_v / TSR_clean over tasks run under both v and clean, and RS is the
    mean of the defined RS_v.
    """
    cs = np.asarray(clean_succ, dtype=np.float64)
    cn = np.asarray(clean_n, dtype=np.float64)
    vs = np.asarray(chaos_succ, dtype=np.float64)
    vn = np.asarray(chaos_n, dtype=np.float64)
    if cs.size == 0 or vs.ndim != 2 or vs.shape[1] == 0:
        return (float("nan"), float("nan"))
    matched = ((vn > 0) & (cn[:, None] > 0)).astype(np.float64)  # (tasks, variants)
    w = _task_weights(cs.size, n_boot, np.random.default_rng(seed))  # (boot, tasks)
    with np.errstate(invalid="ignore", divide="ignore"):
        # Both sides use matched tasks only (tasks run under v *and* clean),
        # as in the point estimate (§4.3).
        tsr_v = (w @ (matched * vs)) / (w @ (matched * vn))           # (boot, variants)
        tsr_c = (w @ (matched * cs[:, None])) / (w @ (matched * cn[:, None]))
        rs_v = np.where(tsr_c > 0, tsr_v / tsr_c, np.nan)
        rs_v = np.where(np.isfinite(rs_v), rs_v, np.nan)
        defined = (~np.isnan(rs_v)).sum(axis=1)
        rs = np.where(defined > 0, np.nansum(rs_v, axis=1) / np.maximum(defined, 1), np.nan)
    return _percentile_ci(rs, confidence)


@dataclass
class PairedTestResult:
    """Wilcoxon signed-rank test on per-task paired scores."""
    n_pairs: int
    mean_diff: float          # mean of (b - a)
    statistic: float
    p_value: float
    ci_diff: tuple[float, float]  # bootstrap CI of mean(b - a) over tasks


def paired_wilcoxon(
    a: list[float],
    b: list[float],
    confidence: float = 0.95,
    n_boot: int = DEFAULT_BOOTSTRAP_SAMPLES,
    seed: int | None = 0,
) -> PairedTestResult:
    """
    Two-sided Wilcoxon signed-rank test of paired per-task scores (b vs a).

    Zero differences are handled with Pratt's method. When every difference is
    zero the test is undefined and p = 1.0 is returned.
    """
    x = np.asarray(a, dtype=np.float64)
    y = np.asarray(b, dtype=np.float64)
    if x.shape != y.shape:
        raise ValueError("paired_wilcoxon needs equal-length paired samples")
    d = y - x
    n = int(d.size)
    if n == 0:
        return PairedTestResult(0, float("nan"), float("nan"), float("nan"),
                                (float("nan"), float("nan")))
    rng = np.random.default_rng(seed)
    boot = d[rng.integers(0, n, size=(n_boot, n))].mean(axis=1)
    ci = _percentile_ci(boot, confidence)
    if np.allclose(d, 0.0):
        return PairedTestResult(n, 0.0, 0.0, 1.0, ci)
    res = scipy_stats.wilcoxon(y, x, zero_method="pratt", alternative="two-sided")
    return PairedTestResult(n, round(float(d.mean()), 4), float(res.statistic),
                            float(res.pvalue), ci)


def holm_correction(p_values: list[float]) -> list[float]:
    """Holm-Bonferroni step-down adjusted p-values (same order as input).

    NaN p-values (tests that could not be run) are left as NaN and are not
    counted in the family size.
    """
    valid = [i for i, p in enumerate(p_values) if p == p]  # p == p is False for NaN
    m = len(valid)
    order = sorted(valid, key=lambda i: p_values[i])
    adjusted = [float("nan")] * len(p_values)
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * p_values[i]))
        adjusted[i] = running
    return adjusted
