"""Environment fingerprint, per-run seeds and the recovery breakdown."""

from __future__ import annotations

import math

from src.core.config import BenchmarkConfig, ChaosProfileConfig
from src.core.environment import capture_environment, config_hash
from src.core.evaluator import TaskResult
from src.core.orchestrator import Orchestrator, RunContext
from src.metrics.calculator import MetricCalculator
from src.tasks.schema import Task
from src.tasks.variant_generator import TaskVariant


def test_environment_fingerprint_has_core_fields_and_never_raises():
    env = capture_environment(BenchmarkConfig(), agent=None)
    for key in ("os", "python", "harness_git_commit", "config_hash", "screen"):
        assert key in env
    assert env["config_hash"] and len(env["config_hash"]) == 16


def test_config_hash_ignores_paths_but_tracks_settings():
    a = BenchmarkConfig(results_dir="r1")
    b = BenchmarkConfig(results_dir="r2")
    c = BenchmarkConfig(repetitions=3)
    assert config_hash(a) == config_hash(b)
    assert config_hash(a) != config_hash(c)


def test_config_hash_tracks_chaos_profile_contents(tmp_path):
    def cfg(first_delay):
        d = tmp_path / str(first_delay)
        d.mkdir()
        (d / "clean.yaml").write_text("profile_name: clean\n", encoding="utf-8")
        (d / "popup_only.yaml").write_text(
            "profile_name: popup_only\nrandomization:\n"
            f"  first_injection_delay_range: [{first_delay}, 3]\n",
            encoding="utf-8")
        return BenchmarkConfig(chaos_profiles=["popup_only"], chaos_profiles_dir=d)

    assert config_hash(cfg(0.5)) != config_hash(cfg(15))


def test_derived_seed_is_stable_and_distinct():
    s1 = Orchestrator.derive_seed(7, "calc_001", "popup", 0)
    assert s1 == Orchestrator.derive_seed(7, "calc_001", "popup", 0)
    assert s1 != Orchestrator.derive_seed(7, "calc_001", "popup", 1)
    assert s1 != Orchestrator.derive_seed(8, "calc_001", "popup", 0)


def _ctx(seed=None):
    task = Task(task_id="calc_001", category="calculator", app="calc", title="t",
                description="d", natural_language_instruction="i",
                success_criteria=[{"type": "clipboard_content", "expected": "1"}])
    prof = ChaosProfileConfig(profile_name="popup")
    prof.randomization.seed = seed
    return RunContext(task=task, variant=TaskVariant(task, "popup", prof), repetition=2,
                      run_id="x")


def test_base_seed_applies_only_when_profile_has_none():
    orch = Orchestrator.__new__(Orchestrator)
    orch._config = BenchmarkConfig(base_seed=42)
    assert orch._run_profile(_ctx()).randomization.seed == Orchestrator.derive_seed(
        42, "calc_001", "popup", 2)
    assert orch._run_profile(_ctx(seed=5)).randomization.seed == 5
    orch._config = BenchmarkConfig()
    assert orch._run_profile(_ctx()).randomization.seed is None


def _r(task, variant, success, disrupted=False, steps=5):
    return TaskResult(task_id=task, variant=variant, repetition=0, run_id="x",
                      all_criteria_met=success, was_actually_disrupted=disrupted,
                      recovered=disrupted and success, meaningful_step_count=steps,
                      elapsed_seconds=1.0, total_steps=steps, agent_name="a", task_max_steps=20)


def test_recovery_breakdown_separates_overhead_from_unaffected():
    results = [
        _r("t1", "clean", True, steps=4), _r("t1", "clean", True, steps=6),   # median 5
        _r("t1", "popup", True, disrupted=True, steps=9),                      # overhead +4
        _r("t1", "popup", True, disrupted=True, steps=5),                      # no overhead
        _r("t1", "popup", False, disrupted=True, steps=12),                    # failure
        _r("t2", "popup", True, disrupted=True, steps=3),                      # no clean baseline
    ]
    rb = MetricCalculator(bootstrap_samples=0).compute_all(results).recovery_breakdown
    assert rb["disrupted_runs"] == 4
    assert rb["disrupted_successes"] == 3
    assert rb["successes_with_clean_baseline"] == 2
    assert rb["successes_with_step_overhead"] == 1
    assert rb["successes_without_step_overhead"] == 1
    assert rb["median_step_overhead"] == 2.0
    assert rb["disrupted_failures"] == 1


def test_recovery_breakdown_without_disruption_is_empty_not_misleading():
    rb = MetricCalculator(bootstrap_samples=0).compute_all(
        [_r("t1", "clean", True)]).recovery_breakdown
    assert rb["disrupted_runs"] == 0 and math.isnan(rb["median_step_overhead"])
