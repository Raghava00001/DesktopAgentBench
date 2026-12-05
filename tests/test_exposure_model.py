"""Exposure model and interval used by scripts/exposure_experiment.py (paper §6)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parent.parent / "scripts" / "exposure_experiment.py"
_spec = importlib.util.spec_from_file_location("exposure_experiment", _PATH)
exp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(exp)


def test_expected_exposure_follows_uniform_cdf():
    rng = (0.5, 3.0)
    assert exp._expected_exposure([0.2], rng) == 0.0          # finished before earliest injection
    assert exp._expected_exposure([5.0], rng) == 1.0          # outlived the latest injection
    assert exp._expected_exposure([1.75], rng) == pytest.approx(0.5)
    assert exp._expected_exposure([0.2, 5.0], rng) == pytest.approx(0.5)


def test_wilson_interval_bounds():
    lo, hi = exp._wilson(0, 40)
    assert lo == 0.0 and 0.08 < hi < 0.1
    lo, hi = exp._wilson(40, 40)
    assert hi == 1.0 and 0.9 < lo < 0.92
    lo, hi = exp._wilson(21, 40)
    assert lo < 21 / 40 < hi


def test_sweep_conditions_hold_everything_but_pacing_fixed():
    delays = {v[1] for v in exp.SWEEP_CONDITIONS.values()}
    assert delays == {(0.5, 3.0)}
    assert exp.SWEEP_CONDITIONS["step_p1"][0] == "step"


def test_replayed_delay_is_deterministic_and_in_range():
    d1 = exp._replayed_first_delay(12345, (0.5, 3.0))
    assert d1 == exp._replayed_first_delay(12345, (0.5, 3.0))
    assert 0.5 <= d1 <= 3.0
    assert exp._replayed_first_delay(None, (0.5, 3.0)) is None
