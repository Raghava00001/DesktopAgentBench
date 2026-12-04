"""Tests for chaos modules."""

from __future__ import annotations

import pytest

from src.chaos.interface import ChaosModule, ChaosContext
from src.chaos.injector import ChaosEvent, ChaosInjector
from src.chaos.scheduler import ChaosScheduler
from src.chaos.registry import ChaosModuleRegistry
from src.chaos.profiles import profile_summary, is_clean_profile, count_enabled_modules
from src.core.config import ChaosProfileConfig


class TestChaosModuleRegistry:
    """Tests for the chaos module registry."""

    def test_register_and_get(self):
        registry = ChaosModuleRegistry()

        class FakeModule(ChaosModule):
            def name(self): return "fake"
            def inject(self, ctx): return ChaosEvent("fake", "test", 0.0)
            def cleanup(self): pass
            def is_safe(self): return True

        registry.register("fake", FakeModule)
        assert registry.get("fake") is FakeModule

    def test_get_unknown_returns_none(self):
        registry = ChaosModuleRegistry()
        assert registry.get("nonexistent") is None


class TestChaosScheduler:
    """Tests for the chaos scheduler."""

    def test_start_stop(self):
        scheduler = ChaosScheduler(seed=42)
        scheduler.start()
        assert scheduler._running
        scheduler.stop()
        assert not scheduler._running

    def test_random_delay(self):
        scheduler = ChaosScheduler(seed=42)
        delay = scheduler._random_delay((10.0, 20.0))
        assert 5.0 < delay < 30.0  # within range + jitter


class TestChaosProfiles:
    """Tests for chaos profile utilities."""

    def test_clean_profile(self):
        profile = ChaosProfileConfig(profile_name="clean")
        assert is_clean_profile(profile)
        assert count_enabled_modules(profile) == 0

    def test_profile_summary(self):
        profile = ChaosProfileConfig(profile_name="test")
        summary = profile_summary(profile)
        assert all(v is False for v in summary.values())
        assert "popup_spawner" in summary

    def test_enabled_modules(self):
        profile = ChaosProfileConfig(profile_name="test")
        profile.popup_spawner.enabled = True
        profile.focus_stealer.enabled = True
        assert count_enabled_modules(profile) == 2
        assert not is_clean_profile(profile)


class TestChaosInjector:
    """Tests for the central chaos injector."""

    def test_configure_clean_profile(self):
        injector = ChaosInjector()
        profile = ChaosProfileConfig(profile_name="clean")
        injector.configure(profile)
        assert len(injector._active_modules) == 0

    def test_event_log_empty_initially(self):
        injector = ChaosInjector()
        assert injector.get_event_log() == []

    def test_is_not_running_initially(self):
        injector = ChaosInjector()
        assert not injector.is_running


def test_first_injection_uses_first_delay_range():
    """Regression: the first injection used frequency_range (10-90 s), so runs
    shorter than that never experienced chaos."""
    from src.chaos.scheduler import ChaosScheduler

    sched = ChaosScheduler(seed=1, jitter_pct=0.0)
    delays: list[float] = []
    sched._random_delay = lambda rng: delays.append(rng) or 999.0  # type: ignore[method-assign]
    sched.start()
    sched.schedule_recurring("popup_spawner", (15.0, 45.0), lambda: None,
                             first_delay_range=(0.5, 3.0))
    sched.stop()
    assert delays == [(0.5, 3.0)]


def test_randomization_config_defaults_to_early_first_injection():
    from src.core.config import ChaosRandomizationConfig

    cfg = ChaosRandomizationConfig()
    assert cfg.first_injection_delay_range[1] <= 5.0


class _CountingModule(ChaosModule):
    """Minimal module that records injections without touching the desktop."""

    def __init__(self) -> None:
        self.calls = 0

    def name(self) -> str:
        return "popup_spawner"

    def configure(self, config: dict) -> None:
        pass

    def is_safe(self) -> bool:
        return True

    def inject(self, context: ChaosContext) -> ChaosEvent:
        import time as _t
        self.calls += 1
        return ChaosEvent(module_name=self.name(), event_type="injected", timestamp=_t.time())

    def cleanup(self) -> None:
        pass


def _step_injector(steps: list[int]) -> tuple[ChaosInjector, _CountingModule]:
    profile = ChaosProfileConfig(profile_name="popup")
    profile.randomization.trigger_mode = "step"
    profile.randomization.trigger_steps = steps
    profile.randomization.step_settle_seconds = 0.0
    inj = ChaosInjector()
    inj.configure(profile)  # no modules enabled; add one by hand
    mod = _CountingModule()
    inj._active_modules["popup_spawner"] = mod
    inj.start()
    return inj, mod


def test_step_trigger_injects_only_at_trigger_steps():
    inj, mod = _step_injector([1, 3])
    fired = [inj.on_agent_step(s) for s in range(5)]
    inj.stop()
    assert fired == [0, 1, 0, 1, 0]
    assert mod.calls == 2
    assert [e.event_type for e in inj.get_event_log()] == ["injected", "injected"]


def test_step_trigger_fires_once_per_step():
    inj, mod = _step_injector([0])
    inj.on_agent_step(0)
    inj.on_agent_step(0)
    inj.stop()
    assert mod.calls == 1


def test_step_trigger_is_noop_in_timed_mode():
    inj = ChaosInjector()
    inj.configure(ChaosProfileConfig(profile_name="clean"))
    inj.start()
    assert inj.on_agent_step(1) == 0
    inj.stop()


def test_trigger_steps_validated_and_sorted():
    from src.core.config import ChaosRandomizationConfig
    assert ChaosRandomizationConfig(trigger_steps=[3, 1, 1]).trigger_steps == [1, 3]
    with pytest.raises(ValueError):
        ChaosRandomizationConfig(trigger_steps=[-1])
