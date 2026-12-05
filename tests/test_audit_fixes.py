"""Regression tests for defects found in the December 2026 code audit."""

from __future__ import annotations

import ctypes
import json
import math
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

ROOT = Path(__file__).resolve().parent.parent


# --------------------------------------------------------------- window matching

@pytest.mark.parametrize("app,title,cls,expected", [
    ("msedge", "New tab - Personal - Microsoft\u200b Edge", "Chrome_WidgetWin_1", True),
    ("taskmgr", "Task Manager", "TaskManagerWindow", True),
    ("explorer", "Home - File Explorer", "CabinetWClass", True),
    ("explorer", "Documents", "CabinetWClass", True),          # title only shows the folder
    ("notepad", "hello.txt - Notepad", "Notepad", True),
    ("calc", "Calculator", "ApplicationFrameWindow", True),
    # an editor showing a task file is not Notepad
    ("notepad", "notepad_001.json - Visual Studio Code", "Chrome_WidgetWin_1", False),
    ("msedge", "msedge notes.txt - Notepad", "Notepad", False),
])
def test_task_window_matching(app, title, cls, expected):
    from src.platform.window_manager import matches_app
    assert matches_app(app, title, cls) is expected


# ---------------------------------------------------------------- chaos seeding

def _popup_profile(seed):
    from src.core.config import ChaosProfileConfig
    p = ChaosProfileConfig(profile_name="t")
    p.popup_spawner.enabled = True
    p.randomization.seed = seed
    return p


def test_chaos_modules_are_seeded_from_the_run_seed():
    from src.chaos.injector import ChaosInjector

    def draws(seed):
        inj = ChaosInjector()
        inj.configure(_popup_profile(seed))
        mod = inj._active_modules["popup_spawner"]
        return [mod._rng.random() for _ in range(3)]

    assert draws(123) == draws(123)
    assert draws(123) != draws(124)


def test_module_seed_is_stable_and_module_specific():
    from src.chaos.interface import module_seed
    assert module_seed(7, "popup_spawner") == module_seed(7, "popup_spawner")
    assert module_seed(7, "popup_spawner") != module_seed(7, "ui_delay")
    assert module_seed(None, "popup_spawner") is None


def test_scheduler_reports_its_seed():
    from src.chaos.scheduler import ChaosScheduler
    assert ChaosScheduler(seed=42).actual_seed == 42


# --------------------------------------------------------------- focus stealer

class _FakeUser32:
    def __init__(self):
        self.calls: list[tuple] = []

    def _rec(self, *a):
        self.calls.append((*a, threading.get_ident()))

    def CreateWindowExW(self, *a):
        self._rec("create")
        return 101

    def ShowWindow(self, h, c): self._rec("show", h)
    def SetForegroundWindow(self, h): self._rec("foreground", h)
    def FlashWindowEx(self, *a): pass
    def IsWindow(self, h): return True
    def DestroyWindow(self, h): self._rec("destroy", h)
    def PeekMessageW(self, *a): return 0
    def TranslateMessage(self, *a): pass
    def DispatchMessageW(self, *a): pass


def _focus_stealer(monkeypatch, steal_seconds):
    """Inject from a separate thread, as the timed scheduler's timer threads do."""
    from src.chaos.interface import ChaosContext
    from src.chaos.modules.focus_stealer import FocusStealer
    fake = _FakeUser32()
    monkeypatch.setattr(ctypes, "windll", NS(user32=fake), raising=False)
    mod = FocusStealer()
    mod.configure({"steal_duration_range": [steal_seconds, steal_seconds]})
    out = {}
    t = threading.Thread(target=lambda: out.update(ev=mod.inject(ChaosContext(target_window_hwnd=55))))
    t.start()
    t.join()
    return mod, fake, out["ev"]


def test_focus_stealer_window_is_destroyed_by_its_owner_thread(monkeypatch):
    mod, fake, ev = _focus_stealer(monkeypatch, 5.0)
    assert ev.event_type == "injected"
    mod.cleanup()  # from the main thread, while the steal is in progress
    create = next(c for c in fake.calls if c[0] == "create")
    destroy = next(c for c in fake.calls if c[0] == "destroy")
    assert destroy[-1] == create[-1]  # destroyed by the thread that created it


def test_focus_stealer_does_not_restore_focus_after_cleanup(monkeypatch):
    mod, fake, _ = _focus_stealer(monkeypatch, 0.2)
    mod.cleanup()      # the run ends mid-steal...
    time.sleep(0.5)    # ...and the steal's own end passes
    assert ("foreground", 55) not in [c[:2] for c in fake.calls]


def test_focus_stealer_restores_focus_when_the_steal_ends(monkeypatch):
    mod, fake, _ = _focus_stealer(monkeypatch, 0.05)
    time.sleep(0.3)
    assert ("foreground", 55) in [c[:2] for c in fake.calls]
    mod.cleanup()


# ------------------------------------------------------------ fake consent prompt

def test_uac_cleanup_presses_no_until_the_dialog_closes(monkeypatch):
    import win32process

    import src.chaos.watchdog as wd
    from src.chaos.modules.uac_faker import UAC_TITLE, UACFaker

    closed = threading.Event()
    mod = UACFaker()
    monkeypatch.setattr(mod, "_show", lambda res: closed.wait(5))
    mod.inject(NS(screen_resolution=(1920, 1080)))
    monkeypatch.setattr(wd, "find_chaos_windows", lambda: [(9, UAC_TITLE), (8, "[DAB] other")])
    monkeypatch.setattr(win32process, "GetWindowThreadProcessId",
                        lambda h: (0, __import__("os").getpid()))
    pressed = []

    def fake_close(hwnd):
        pressed.append(hwnd)
        closed.set()

    monkeypatch.setattr(wd, "close_chaos_window", fake_close)
    mod.cleanup(poll_seconds=0.01)
    assert set(pressed) == {9}
    assert not mod._threads


# -------------------------------------------------------------------- evaluator

def _task(**kw):
    from src.tasks.schema import Task
    base = json.loads((ROOT / "tasks/dev/notepad/notepad_001.json").read_text(encoding="utf-8"))
    base.update(kw)
    return Task(**base)


def test_criterion_keys_do_not_collide():
    from src.core.evaluator import _criterion_key
    from src.tasks.schema import SuccessCriterion
    a = SuccessCriterion(type="clipboard_content", expected="12")
    b = SuccessCriterion(type="clipboard_content", expected="34")
    assert _criterion_key(0, a) != _criterion_key(1, b)


def test_partial_credit_skips_criteria_that_cannot_fail():
    from src.core.evaluator import _scoreable_partial_criteria
    task = _task(partial_credit_criteria=[
        {"type": "app_launched", "process": "notepad.exe", "weight": 0.3},   # harness-launched
        {"type": "app_launched", "process": "explorer.exe", "weight": 0.3},  # always running
        {"type": "text_typed", "content": "x", "weight": 0.2},               # no checker
        {"type": "file_exists", "path": "%USERPROFILE%\\Desktop\\x.txt", "weight": 0.2},
    ])
    assert [pc.type for pc in _scoreable_partial_criteria(task)] == ["file_exists"]


def test_checker_exceptions_are_evaluation_errors_not_agent_errors(monkeypatch):
    import src.core.evaluator as ev

    def boom(c):
        raise RuntimeError("checker broke")

    monkeypatch.setitem(ev.CRITERION_CHECKERS, "file_exists", boom)
    task = _task(partial_credit_criteria=[
        {"type": "file_exists", "path": "%USERPROFILE%\\Desktop\\x.txt", "weight": 1.0}])
    r = ev.Evaluator().evaluate(task=task, variant="clean", repetition=0, run_id="r",
                                agent_name="a", actions=[], chaos_events=[],
                                pre_state={}, post_state={}, agent_signaled_done=True)
    assert r.agent_error is None
    assert any("checker broke" in e for e in r.evaluation_errors)
    assert r.partial_credit == 0.0


def test_app_launched_matches_exact_image_name(monkeypatch):
    from src.core.evaluator import check_app_launched
    from src.tasks.schema import SuccessCriterion
    long_name = "SomeVeryLongApplicationName.exe"  # > 25 characters
    out = f'"{long_name}","1234","Console","1","10,000 K"\n'
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: NS(stdout=out))
    assert check_app_launched(SuccessCriterion(type="app_launched", process=long_name))
    assert not check_app_launched(SuccessCriterion(type="app_launched", process="Some.exe"))


# ------------------------------------------------------------- metrics and stats

def test_holm_leaves_nan_out_of_the_family():
    from src.metrics.statistics import holm_correction
    adj = holm_correction([0.01, float("nan"), 0.04])
    assert math.isnan(adj[1])
    assert adj[0] == pytest.approx(0.02) and adj[2] == pytest.approx(0.04)


def test_rs_bootstrap_ignores_chaos_runs_without_a_clean_baseline():
    from src.metrics.statistics import bootstrap_rs_ci
    # Task 0: matched, RS exactly 1. Task 1: chaos runs that all fail, but no
    # clean runs, so it is not a matched task and must not lower RS.
    ci = bootstrap_rs_ci([1.0, 0.0], [2.0, 0.0], [[1.0], [0.0]], [[2.0], [2.0]],
                         n_boot=500, seed=1)
    assert ci == (pytest.approx(1.0), pytest.approx(1.0))


def test_per_variant_table_prints_na_not_nan():
    from src.metrics.reporter import fmt_metric
    assert fmt_metric(float("nan")) == "n/a"
    src_text = (ROOT / "src/metrics/reporter.py").read_text(encoding="utf-8")
    assert "{val:.4f}" not in src_text


# ------------------------------------------------------------------- registries

def test_entry_point_discovery_uses_group_selection(monkeypatch):
    import importlib.metadata as md

    from src.agents.registry import AgentRegistry

    class EP:
        name = "plugin_agent"

        def load(self):
            return type("PluginAgent", (), {})

    def entry_points(*, group):  # the 3.12 API: selection by keyword only
        return [EP()] if group == "desktopagentbench.agents" else []

    monkeypatch.setattr(md, "entry_points", entry_points)
    reg = AgentRegistry()
    reg.discover_entry_points()
    assert reg.get("plugin_agent") is not None


# --------------------------------------------------------------- claude agent

def test_cua_malformed_tool_input_becomes_an_error_result():
    sys.path.insert(0, str(ROOT / "tests"))
    from test_claude_agents import FakeClient, FakeIO, response, run_loop, text, tool_use

    from src.agents.claude.computer_use import ClaudeComputerUseAgent
    client = FakeClient([
        response(tool_use("t1", "left_click", {"coordinate": "not-a-point"}),
                 tool_use("t2", "wait", {"duration": None})),
        response(text("done"), stop="end_turn"),
    ])
    agent = ClaudeComputerUseAgent(client=client, io=FakeIO())
    agent.setup("x", {"app": "notepad"})
    actions = run_loop(agent)
    assert actions[0][0].action_type == "invalid_input" and actions[0][1] is False
    results = client.calls[1]["messages"][-1]["content"]
    assert results[0]["tool_use_id"] == "t1" and results[0].get("is_error")
    assert results[1]["tool_use_id"] == "t2"  # answered too (skipped after the failure)


def test_cua_num_parsing_falls_back_on_none():
    from src.agents.claude.computer_use import _num
    assert _num(None, 1.0, float) == 1.0
    assert _num("x", 3, int) == 3
    assert _num("2", 3, int) == 2


# --------------------------------------------------------------- process cleanup

def test_new_app_processes_closed_only_when_none_ran_before(monkeypatch):
    import psutil

    from src.platform.process_manager import ProcessManager
    killed = []
    monkeypatch.setattr(psutil, "Process", lambda pid: NS(kill=lambda: killed.append(pid)))
    pm = ProcessManager()
    monkeypatch.setattr(pm, "running_pids", lambda names: {
        "CalculatorApp.exe": {11}, "msedge.exe": {21, 22}})
    before = {"CalculatorApp.exe": set(), "msedge.exe": {21}}  # user's Edge was open
    assert pm.close_new_app_processes(before) == 1
    assert killed == [11]


def test_launch_keeps_quoted_paths_with_spaces(monkeypatch):
    from src.platform.process_manager import ProcessManager
    seen = {}

    def fake_popen(cmd, **kw):
        seen["cmd"] = cmd
        return NS(pid=1, poll=lambda: None)

    monkeypatch.setattr(subprocess, "Popen", fake_popen)
    ProcessManager().launch("x", '"C:\\Program Files\\App\\app.exe" --flag', wait_seconds=0)
    assert seen["cmd"] == ["C:\\Program Files\\App\\app.exe", "--flag"]


# -------------------------------------------------------------------- scripts

def test_release_report_handles_undefined_metrics(tmp_path):
    from src.metrics.reporter import METRICS_SCHEMA_VERSION
    session = tmp_path / "results" / "session_x"
    session.mkdir(parents=True)
    metric = {"value": None, "per_variant": {"popup": None}}
    (session / "metrics.json").write_text(json.dumps({
        "metrics_version": METRICS_SCHEMA_VERSION, "agent_name": "noop",
        **{k: metric for k in ("tsr", "rs", "rr", "uar", "har", "lhdi", "its")},
    }), encoding="utf-8")
    r = subprocess.run([sys.executable, str(ROOT / "scripts/generate_release_package.py")],
                       cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    report = (tmp_path / "results" / "release_report.md").read_text(encoding="utf-8")
    assert "n/a" in report and "v1.0" not in report


def test_audit_treats_a_help_request_as_an_agent_ending():
    text_ = (ROOT / "scripts/audit_sessions.py").read_text(encoding="utf-8")
    assert "HELP_REQUEST_ACTION_TYPES" in text_
