"""
Main evaluation orchestrator for DesktopAgentBench.

Implements the core evaluation loop:
    for each task → for each variant → for each repetition:
        setup → inject chaos → run agent → evaluate → record → restore
"""

from __future__ import annotations

import logging
import os
import shutil
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from src.core.config import BenchmarkConfig, ChaosProfileConfig
from src.core.evaluator import Evaluator, TaskResult
from src.core.recorder import Recorder
from src.tasks.schema import Task
from src.tasks.loader import TaskLoader
from src.tasks.split_manager import SplitManager
from src.tasks.variant_generator import VariantGenerator, TaskVariant
from src.chaos.injector import ChaosInjector
from src.agents.adapter import AgentAdapter
from src.agents.registry import get_agent_registry
from src.metrics.calculator import MetricCalculator, BenchmarkMetrics
from src.metrics.reporter import Reporter
from src.platform.process_manager import ProcessManager
from src.platform.window_manager import WindowManager

logger = logging.getLogger(__name__)

# Matches the evaluator's error-streak rule for unrecoverable runs.
MAX_CONSECUTIVE_ERRORS = 3


@dataclass
class RunContext:
    """Context for a single task-variant-repetition execution."""
    task: Task
    variant: TaskVariant
    repetition: int
    run_id: str
    start_time: float = 0.0


class Orchestrator:
    """
    Main benchmark orchestrator.

    Coordinates the full evaluation pipeline: task loading, variant generation,
    chaos injection, agent execution, evaluation, and reporting.
    """

    def __init__(self, config: BenchmarkConfig) -> None:
        self._config = config
        self._evaluator = Evaluator()
        self._chaos = ChaosInjector()
        self._process_mgr = ProcessManager()
        self._window_mgr = WindowManager()
        self._metric_calc = MetricCalculator(config.confidence_level)
        self._reporter = Reporter(config.results_dir)
        self._all_results: list[TaskResult] = []

    def run(self) -> BenchmarkMetrics:
        """
        Execute the full benchmark and return aggregate metrics.
        """
        run_session_id = f"session_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        logger.info(f"Starting benchmark session: {run_session_id}")
        logger.info(f"Config: split={self._config.split}, reps={self._config.repetitions}")

        # 1. Load tasks
        task_loader = TaskLoader(self._config.tasks_dir)
        split_mgr = SplitManager()

        all_tasks = task_loader.load_all()
        tasks = split_mgr.filter_by_split(all_tasks, self._config.split.value)

        if self._config.task_filter:
            tasks = [t for t in tasks if t.task_id in self._config.task_filter]

        if self._config.category_filter:
            tasks = [t for t in tasks if t.category in self._config.category_filter]

        logger.info(f"Loaded {len(tasks)} tasks")

        if not tasks:
            logger.warning("No tasks to run!")
            return BenchmarkMetrics(
                agent_name="unknown", total_runs=0, total_tasks=0, total_variants=0
            )

        # 2. Load chaos profiles
        chaos_profiles = self._load_chaos_profiles()

        # 3. Generate variants
        variant_gen = VariantGenerator(
            profiles_dir=self._config.chaos_profiles_dir,
            combined_profiles=list(chaos_profiles.values()),
            generate_isolated=self._config.generate_isolated_variants,
        )

        # 4. Load agent
        agent = self._load_agent()
        logger.info(f"Agent: {agent.name()} v{agent.version()}")

        # 5. Execute
        from src.chaos.watchdog import sweep_chaos_windows
        sweep_chaos_windows(" from a previous session")
        self._all_results = []
        global_start = time.time()
        global_deadline = global_start + (self._config.global_timeout_minutes * 60)

        globally_timed_out = False
        for task_idx, task in enumerate(tasks):
            if globally_timed_out:
                break

            logger.info(f"Task [{task_idx+1}/{len(tasks)}]: {task.task_id} — {task.title}")

            variants = variant_gen.generate(task)
            logger.info(f"  Generated {len(variants)} variants")

            for variant in variants:
                if globally_timed_out:
                    break

                for rep in range(self._config.repetitions):
                    if time.time() > global_deadline:
                        logger.warning("Global timeout reached — stopping benchmark")
                        globally_timed_out = True
                        break

                    run_id = f"{run_session_id}/{task.task_id}_{variant.variant_name}_rep{rep}"
                    ctx = RunContext(
                        task=task,
                        variant=variant,
                        repetition=rep,
                        run_id=run_id,
                    )

                    result = self._execute_single_run(ctx, agent)
                    self._all_results.append(result)

                    status = "OK" if result.all_criteria_met else "FAIL"
                    logger.info(
                        f"  [{status}] {variant.variant_name} rep{rep}: "
                        f"steps={result.total_steps}, "
                        f"time={result.elapsed_seconds:.1f}s, "
                        f"partial={result.partial_credit:.2f}"
                    )

        # 6. Compute metrics
        metrics = self._metric_calc.compute_all(self._all_results)
        from src.core.environment import capture_environment
        metrics.environment = capture_environment(self._config, agent)

        # 7. Generate reports
        self._reporter.generate_json(metrics, run_session_id)
        report_path = self._reporter.generate_markdown(metrics, run_session_id)
        logger.info(f"Report generated: {report_path}")

        return metrics

    @staticmethod
    def _prepare_preconditions(task: Task) -> None:
        """Create the task's required input files/folders fresh for every run.

        Runs after _clean_task_artifacts, so a task that edits an input file in
        place (its success path is also a precondition) starts from the seed.
        """
        seeds = task.preconditions.file_seeds
        for raw in task.preconditions.files_required:
            p = Path(os.path.expandvars(raw))
            seed = seeds.get(raw)
            try:
                if seed == "<dir>" or (seed is None and not p.suffix):
                    p.mkdir(parents=True, exist_ok=True)
                    continue
                p.parent.mkdir(parents=True, exist_ok=True)
                if p.is_dir():
                    shutil.rmtree(p)
                if seed == "<image>" or (seed is None and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".bmp")):
                    from PIL import Image, ImageDraw
                    img = Image.new("RGB", (320, 240), "white")
                    ImageDraw.Draw(img).rectangle((60, 60, 260, 180), outline="black", width=4)
                    img.save(p)
                else:
                    p.write_text(seed or "", encoding="utf-8")
            except OSError as e:
                logger.warning(f"Could not prepare precondition {p}: {e}")

    @staticmethod
    def _clean_task_artifacts(task: Task) -> None:
        """Remove files/dirs/clipboard that success criteria will check.

        This prevents stale artifacts from a prior run leaking into
        the current evaluation and inflating scores.
        """
        for criterion in task.success_criteria:
            if criterion.path:
                expanded = os.path.expandvars(criterion.path)
                p = Path(expanded)
                try:
                    if p.is_file():
                        p.unlink()
                    elif p.is_dir():
                        shutil.rmtree(p)
                except OSError:
                    pass
            if criterion.type == "clipboard_content":
                try:
                    import win32clipboard
                    win32clipboard.OpenClipboard()
                    win32clipboard.EmptyClipboard()
                    win32clipboard.CloseClipboard()
                except Exception:
                    pass
            if criterion.type == "window_exists" and criterion.window_title == "Task Manager":
                try:
                    import psutil
                    for proc in psutil.process_iter(['name']):
                        if proc.info['name'] and proc.info['name'].lower() == 'taskmgr.exe':
                            proc.kill()
                except Exception:
                    pass
            if criterion.type == "registry_value" and criterion.registry_key:
                try:
                    import winreg
                    key_path = criterion.registry_key
                    expected = criterion.registry_value
                    if expected == "0":
                        reset_val = 1
                    elif expected == "1":
                        reset_val = 0
                    else:
                        reset_val = 0
                    
                    parts = key_path.split("\\", 1)
                    if len(parts) >= 2:
                        hive_map = {
                            "HKEY_CURRENT_USER": winreg.HKEY_CURRENT_USER,
                            "HKCU": winreg.HKEY_CURRENT_USER,
                            "HKEY_LOCAL_MACHINE": winreg.HKEY_LOCAL_MACHINE,
                            "HKLM": winreg.HKEY_LOCAL_MACHINE,
                        }
                        hive = hive_map.get(parts[0].upper())
                        if hive is not None:
                            subkey_parts = parts[1].rsplit("\\", 1)
                            subkey = subkey_parts[0]
                            value_name = subkey_parts[1] if len(subkey_parts) > 1 else ""
                            # Reset only a key that already exists: creating keys
                            # here would write to the host registry even for runs
                            # (e.g. the no-op agent) that never touch it.
                            try:
                                with winreg.OpenKey(hive, subkey, 0, winreg.KEY_SET_VALUE) as key:
                                    winreg.SetValueEx(key, value_name, 0, winreg.REG_DWORD, reset_val)
                            except FileNotFoundError:
                                logger.debug(f"Registry key absent, not created: {subkey}")
                except Exception:
                    pass

    @staticmethod
    def derive_seed(base_seed: int, task_id: str, variant: str, repetition: int) -> int:
        """Stable per-run seed (independent of Python's hash randomisation)."""
        import hashlib
        key = f"{base_seed}|{task_id}|{variant}|{repetition}".encode()
        return int.from_bytes(hashlib.sha256(key).digest()[:4], "big")

    def _run_profile(self, ctx: RunContext) -> ChaosProfileConfig:
        """Variant profile with the run-wide trigger override and derived seed applied."""
        profile = self._apply_trigger_override(ctx.variant.chaos_profile)
        base = self._config.base_seed
        if base is not None and profile.randomization.seed is None:
            profile = profile.model_copy(deep=True)
            profile.randomization.seed = self.derive_seed(
                base, ctx.task.task_id, ctx.variant.variant_name, ctx.repetition)
        return profile

    def _apply_trigger_override(self, profile: ChaosProfileConfig) -> ChaosProfileConfig:
        """Apply the run-wide chaos trigger override (if any) to a variant profile."""
        mode = self._config.chaos_trigger_mode
        steps = self._config.chaos_trigger_steps
        if mode is None and steps is None:
            return profile
        profile = profile.model_copy(deep=True)
        if mode is not None:
            profile.randomization.trigger_mode = mode
        if steps is not None:
            profile.randomization.trigger_steps = sorted(set(steps))
        return profile

    def _execute_single_run(
        self,
        ctx: RunContext,
        agent: AgentAdapter,
    ) -> TaskResult:
        """Execute a single task-variant-repetition."""
        task = ctx.task
        variant = ctx.variant
        recorder = Recorder(self._config.results_dir, ctx.run_id)
        app_procs_before: dict[str, set[int]] = {}

        try:
            # --- Clean stale artifacts from prior runs ---
            self._clean_task_artifacts(task)
            self._prepare_preconditions(task)

            # --- Setup ---
            pre_state = self._process_mgr.capture_state()

            # Launch required app
            launch_failed = False
            app_procs_before = self._process_mgr.snapshot_app_processes(
                task.preconditions.apps_required)
            if task.preconditions.apps_required:
                for app in task.preconditions.apps_required:
                    try:
                        self._process_mgr.launch(app, app, wait_seconds=0.2)
                    except Exception as e:
                        logger.warning(f"Failed to launch {app}: {e}")
                        launch_failed = True

            # Find target window
            target_window = None
            if task.app and not launch_failed:
                target_window = self._window_mgr.wait_for_task_window(
                    task.app,
                    timeout_seconds=3.0 if task.preconditions.apps_required else 0.0,
                )

            # Configure chaos
            run_profile = self._run_profile(ctx)
            self._chaos.configure(
                profile=run_profile,
                target_hwnd=target_window.hwnd if target_window else None,
                target_title=target_window.title if target_window else "",
                target_process=task.app,
            )

            # Scripted fixtures (harness validation only) are told the task and
            # variant explicitly; real agents never receive this.
            if getattr(agent, "is_scripted_fixture", False):
                agent.set_fixture_context(task.task_id, variant.variant_name)

            # Initialize agent
            agent.setup(
                task_instruction=task.natural_language_instruction,
                app_info={
                    "app": task.app,
                    "category": task.category,
                    "preconditions": task.preconditions.model_dump(),
                },
            )

            # --- Execute ---
            recorder.start(metadata={
                "task_id": task.task_id,
                "variant": variant.variant_name,
                "repetition": ctx.repetition,
                "agent": agent.name(),
                "chaos_profile": variant.chaos_profile.profile_name,
                "chaos_seed": run_profile.randomization.seed,
                "chaos_trigger_mode": run_profile.randomization.trigger_mode,
                "chaos_trigger_steps": run_profile.randomization.trigger_steps,
            })

            self._chaos.start()
            ctx.start_time = time.time()
            task_deadline = ctx.start_time + task.timeout_seconds

            step = 0
            consecutive_errors = 0
            timed_out = False
            agent_done = False

            while step < task.max_steps:
                if time.time() > task_deadline:
                    timed_out = True
                    break

                step_started = time.time()
                try:
                    screenshot = agent.get_screenshot()
                    a11y_tree = None
                    if agent.supports_accessibility_tree():
                        from src.platform.a11y import capture_foreground_tree
                        a11y_tree = capture_foreground_tree()

                    action = agent.decide(screenshot, a11y_tree, task.natural_language_instruction)

                    # Step-triggered chaos fires after the agent has observed and
                    # decided, but before its action lands (no-op in timed mode).
                    self._chaos.on_agent_step(step)

                    success = agent.execute_action(action)

                    # Record step
                    recorder.log_step(
                        action_type=action.action_type,
                        action_parameters=action.parameters,
                        screenshot=screenshot,
                        action_reasoning=action.reasoning,
                        chaos_events_active=self._chaos.get_active_module_names(),
                        agent_state=agent.get_state(),
                        error=None if success else "Action execution failed",
                    )

                    step += 1
                    consecutive_errors = 0 if success else consecutive_errors + 1

                    if agent.signals_done():
                        agent_done = True
                        break
                    if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                        logger.warning(f"{ctx.run_id}: {consecutive_errors} consecutive "
                                       "failed steps; ending the run")
                        break

                    self._pace_step(step_started)

                except Exception as e:
                    recorder.log_step(
                        action_type="error",
                        action_parameters={},
                        error=str(e),
                    )
                    step += 1
                    consecutive_errors += 1
                    # The evaluator classes this as unrecoverable (error_streak,
                    # which counts failed actions and exceptions alike); stop
                    # instead of spending the step budget (and API calls).
                    if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                        logger.warning(f"{ctx.run_id}: {consecutive_errors} consecutive "
                                       "agent errors; ending the run")
                        break

            # --- Teardown ---
            self._chaos.stop()
            self._chaos.cleanup()
            from src.chaos.watchdog import sweep_chaos_windows
            cleanup_leftovers = sweep_chaos_windows(f" after {ctx.run_id}")

            # Persist every chaos event (with its original timestamp) so that
            # chaos_events.jsonl and metadata.total_chaos_events are accurate
            # and disruption can be re-derived offline from the logs.
            for ev in self._chaos.get_event_log():
                recorder.log_chaos_event(
                    module_name=ev.module_name,
                    event_type=ev.event_type,
                    parameters={**ev.details, "duration_seconds": ev.duration_seconds},
                    affected_window=str(ev.affected_hwnd) if ev.affected_hwnd else None,
                    timestamp=ev.timestamp,
                )

            recorder.stop()
            agent.teardown()

            post_state = self._process_mgr.capture_state()

            # --- Evaluate ---
            actions = recorder.get_actions()
            chaos_events = self._chaos.get_event_log()

            result = self._evaluator.evaluate(
                task=task,
                variant=variant.variant_name,
                repetition=ctx.repetition,
                run_id=ctx.run_id,
                actions=actions,
                chaos_events=chaos_events,
                agent_name=agent.name(),
                agent_signaled_done=agent_done,
                timed_out=timed_out,
                pre_state=pre_state,
                post_state=post_state,
            )
            result.chaos_cleanup_leftovers = cleanup_leftovers

            return result

        except Exception as e:
            logger.error(f"Run failed: {ctx.run_id}: {e}")
            recorder.stop()

            return TaskResult(
                task_id=task.task_id,
                variant=variant.variant_name,
                repetition=ctx.repetition,
                run_id=ctx.run_id,
                agent_name=agent.name(),
                agent_error=str(e),
                is_unrecoverable=True,
            )

        finally:
            # Cleanup launched processes, including what packaged-app launchers
            # hand off to (CalculatorApp.exe), so no app state leaks into the next run.
            for app in task.preconditions.apps_required:
                self._process_mgr.terminate(app, timeout=0.2)
            try:
                self._process_mgr.close_new_app_processes(app_procs_before)
            except Exception as e:
                logger.debug(f"Could not close app processes: {e}")

    def _pace_step(self, step_started: float) -> None:
        """Sleep so each step takes at least min_step_interval_seconds."""
        remaining = self._config.min_step_interval_seconds - (time.time() - step_started)
        if remaining > 0:
            time.sleep(remaining)

    def _load_agent(self) -> AgentAdapter:
        """Load the configured agent."""
        registry = get_agent_registry()
        registry.discover_builtins()
        agent_class = registry.load_from_spec(self._config.agent)
        return agent_class()

    def _load_chaos_profiles(self) -> dict[str, ChaosProfileConfig]:
        """Load chaos profiles from config."""
        profiles: dict[str, ChaosProfileConfig] = {}
        profiles_dir = self._config.chaos_profiles_dir

        for name in self._config.chaos_profiles:
            profile_path = profiles_dir / f"{name}.yaml"
            if profile_path.exists():
                from src.core.config import load_chaos_profile
                profiles[name] = load_chaos_profile(profile_path)
            else:
                logger.warning(f"Chaos profile not found: {profile_path}")

        return profiles
