"""
Exposure-by-trigger-mode experiment (paper Section 6, Table 1).

Measures how often chaos actually reaches an agent under four scheduling
conditions, holding the agent (no-op, 3 steps), tasks, chaos module and seeds
fixed:

  v1_timed          first injection drawn from the module frequency (15-45 s),
                    as in the withdrawn v1 pilot; 1 s per step
  timed_unpaced     v2 timed mode: first injection after 0.5-3 s; no pacing
  timed_paced       v2 timed mode with 1 s per step
  step              v2 step-triggered mode at step 1; no pacing

Only the popup module is used: its windows belong to this process and are
closed by cleanup. The calculator tasks are used because their only side
effects are launching Calculator and clearing the clipboard.

Usage:
    python scripts/exposure_experiment.py --reps 3 --out results/exposure_experiment
Writes summary.json and summary.md in --out.
"""

from __future__ import annotations

import argparse
import json
import logging
import statistics
import sys
import tempfile
import time
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.core.config import BenchmarkConfig  # noqa: E402
from src.core.evaluator import _detect_disruption  # noqa: E402
from src.core.orchestrator import Orchestrator  # noqa: E402
from src.chaos.scheduler import ChaosScheduler  # noqa: E402
from src.core.recorder import ChaosEventRecord, RecordedStep  # noqa: E402

CALC_TASKS = [f"calc_00{i}" for i in range(1, 9)]
CHAOS_VARIANT = "popup_only"

CONDITIONS = {
    #  name:            (trigger, first_delay_range, step_interval)
    "v1_timed":        ("timed", (15.0, 45.0), 1.0),
    "timed_unpaced":   ("timed", (0.5, 3.0), 0.0),
    "timed_paced":     ("timed", (0.5, 3.0), 1.0),
    "step":            ("step", (0.5, 3.0), 0.0),
}

# Pacing sweep (--sweep): timed mode at several agent step intervals, plus step
# mode at a slow pace, to test the exposure model in _expected_exposure().
SWEEP_CONDITIONS = {
    **{f"timed_p{i:g}": ("timed", (0.5, 3.0), i) for i in (0.0, 0.25, 0.5, 1.0, 1.5, 2.0)},
    "step_p1": ("step", (0.5, 3.0), 1.0),
}
ALL_CONDITIONS = {**CONDITIONS, **SWEEP_CONDITIONS}


def _profiles(dir_: Path, first_delay: tuple[float, float]) -> None:
    off = {m: {"enabled": False} for m in (
        "popup_spawner", "focus_stealer", "ui_delay", "window_resizer", "uac_faker",
        "notification_spoofer", "scroll_hider")}
    clean = {"profile_name": "clean", "description": "baseline", **off,
             "randomization": {"seed": None, "injection_jitter_pct": 0}}
    popup = {"profile_name": CHAOS_VARIANT, "description": "popup only", **off,
             "popup_spawner": {"enabled": True, "frequency_range": [15, 45],
                               "duration_range": [3, 10], "max_concurrent": 2},
             "randomization": {"seed": None, "injection_jitter_pct": 0,
                               "first_injection_delay_range": list(first_delay)}}
    (dir_ / "clean.yaml").write_text(yaml.safe_dump(clean), encoding="utf-8")
    (dir_ / f"{CHAOS_VARIANT}.yaml").write_text(yaml.safe_dump(popup), encoding="utf-8")


def _load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def _replayed_first_delay(seed: int | None, first_delay: tuple[float, float]) -> float | None:
    """The first-injection delay the run's seeded scheduler drew (jitter 0)."""
    if seed is None:
        return None
    return ChaosScheduler(seed=seed, jitter_pct=0)._random_delay(first_delay)


def _summarise(session: Path, first_delay: tuple[float, float] = (0.5, 3.0)) -> dict:
    rows = {"clean": [], CHAOS_VARIANT: []}
    for run in sorted(d for d in session.iterdir() if (d / "metadata.json").exists()):
        meta = json.loads((run / "metadata.json").read_text(encoding="utf-8"))
        steps = [RecordedStep(**s) for s in _load_jsonl(run / "actions.jsonl")]
        events = [ChaosEventRecord(**e) for e in _load_jsonl(run / "chaos_events.jsonl")]
        inj = [e for e in events if e.event_type in ("inject", "injected")]
        first_inj = min((e.elapsed_seconds for e in inj), default=None)
        # Lag from the first injection to the next recorded agent step.
        lag = None
        if first_inj is not None:
            later = [s.elapsed_seconds - first_inj for s in steps if s.elapsed_seconds >= first_inj]
            lag = min(later) if later else None
        last_step = max((s.elapsed_seconds for s in steps), default=0.0)
        drawn = _replayed_first_delay(meta.get("chaos_seed"), first_delay)
        rows.setdefault(meta["variant"], []).append({
            "drawn_delay_s": drawn,
            "replay_predicts_exposed": None if drawn is None else drawn <= last_step,
            "injected": bool(inj),
            "disrupted": _detect_disruption(steps, events),
            "seconds": float(meta.get("total_seconds", 0.0)),
            "last_step_s": last_step,
            "first_injection_s": first_inj,
            "lag_s": lag,
        })
    out = {}
    for variant, rs in rows.items():
        n = len(rs)
        k = sum(r["disrupted"] for r in rs)
        lags = [r["lag_s"] for r in rs if r["lag_s"] is not None]
        out[variant] = {
            "runs": n,
            "with_injection": sum(r["injected"] for r in rs),
            "disrupted": k,
            "exposure": round(k / n, 4) if n else None,
            "exposure_ci95": [round(x, 4) for x in _wilson(k, n)] if n else None,
            "median_seconds": round(statistics.median(r["seconds"] for r in rs), 2) if n else None,
            "median_last_step_s": round(statistics.median(r["last_step_s"] for r in rs), 3) if n else None,
            "injection_to_next_step_s": ({"min": round(min(lags), 3),
                                          "median": round(statistics.median(lags), 3),
                                          "max": round(max(lags), 3)} if lags else None),
            "_last_steps": [r["last_step_s"] for r in rs],
            "replay_agreement": sum(r["replay_predicts_exposed"] == r["disrupted"] for r in rs
                                    if r["replay_predicts_exposed"] is not None),
            "clock_offset_s": ([round(r["first_injection_s"] - r["drawn_delay_s"], 3) for r in rs
                                if r["first_injection_s"] is not None and r["drawn_delay_s"] is not None]),
        }
    return out


def _wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion."""
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / den
    return (max(0.0, centre - half), min(1.0, centre + half))


def _expected_exposure(last_steps: list[float], first_delay: tuple[float, float]) -> float:
    """Exposure predicted for timed mode.

    The first injection is drawn uniformly from first_delay (no jitter), measured
    from chaos start, and a run is disrupted iff an injection precedes a recorded
    agent step. So run r is exposed iff the drawn delay is <= its last step time,
    which has probability F(t_last) for the uniform CDF F. Averaging over the
    observed runs gives the expected exposure rate.
    """
    lo, hi = first_delay
    return sum(min(1.0, max(0.0, (t - lo) / (hi - lo))) for t in last_steps) / len(last_steps)


def _add_prediction(res: dict, trigger: str, first_delay: tuple[float, float]) -> None:
    for variant in res:
        if not isinstance(res[variant], dict) or "_last_steps" not in res[variant]:
            continue
        last = res[variant].pop("_last_steps")
        if variant == CHAOS_VARIANT and trigger == "timed" and last:
            res[variant]["predicted_exposure"] = round(_expected_exposure(last, first_delay), 4)
        else:  # the per-run replay only applies to timed chaos runs
            res[variant].pop("replay_agreement", None)
            res[variant].pop("clock_offset_s", None)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--out", type=Path, default=Path("results/exposure_experiment"))
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--conditions", default=None,
                    help="comma-separated condition names (default: the four Table 1 conditions)")
    ap.add_argument("--sweep", action="store_true",
                    help="run the pacing sweep instead (writes sweep.json / sweep.md)")
    ap.add_argument("--reuse", action="store_true",
                    help="summarise an existing complete session (one with metrics.json) "
                         "for a condition instead of rerunning it")
    args = ap.parse_args()
    logging.basicConfig(level=logging.WARNING)
    args.out.mkdir(parents=True, exist_ok=True)

    summary: dict = {"tasks": CALC_TASKS, "reps": args.reps, "seed": args.seed,
                     "agent": "noop", "chaos_module": "popup_spawner", "conditions": {}}
    names = (args.conditions.split(",") if args.conditions
             else list(SWEEP_CONDITIONS if args.sweep else CONDITIONS))
    stem = "sweep" if args.sweep else "summary"
    for name in names:
        trigger, first_delay, interval = ALL_CONDITIONS[name]
        done = sorted((args.out / name).glob("session_*/metrics.json"))
        if args.reuse and done:
            session = done[-1].parent
            res = _summarise(session, first_delay)
            res.update({"trigger": trigger, "first_injection_delay_range": list(first_delay),
                        "min_step_interval_seconds": interval, "session": session.name,
                        "wall_seconds": None, "reused": True})
            _add_prediction(res, trigger, first_delay)
            summary["conditions"][name] = res
            c = res[CHAOS_VARIANT]
            print(f"{name:15s} exposure {c['disrupted']}/{c['runs']}  (reused {session.name})", flush=True)
            continue
        with tempfile.TemporaryDirectory() as tmp:
            prof_dir = Path(tmp)
            _profiles(prof_dir, first_delay)
            cfg = BenchmarkConfig(
                task_filter=CALC_TASKS, repetitions=args.reps,
                chaos_profiles=[CHAOS_VARIANT], generate_isolated_variants=False,
                chaos_profiles_dir=prof_dir, results_dir=(args.out / name).resolve(),
                agent="noop", base_seed=args.seed, min_step_interval_seconds=interval,
                chaos_trigger_mode=trigger, chaos_trigger_steps=[1] if trigger == "step" else None,
            )
            started = time.time()
            Orchestrator(cfg).run()
        session = max((args.out / name).glob("session_*"), key=lambda p: p.stat().st_mtime)
        res = _summarise(session, first_delay)
        res.update({"trigger": trigger, "first_injection_delay_range": list(first_delay),
                    "min_step_interval_seconds": interval, "session": session.name,
                    "wall_seconds": round(time.time() - started, 1)})
        _add_prediction(res, trigger, first_delay)
        summary["conditions"][name] = res
        c = res[CHAOS_VARIANT]
        print(f"{name:15s} exposure {c['disrupted']}/{c['runs']}  median run {c['median_seconds']} s", flush=True)

    (args.out / f"{stem}.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    lines = ["| Condition | Trigger | First injection (s) | Step interval (s) | Chaos runs | "
             "With injection | Exposed | Exposure [95% CI] | Predicted | Median last step (s) | "
             "Injection-to-step lag (s) | Seed replay agrees | Clean runs with injection |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for name, r in summary["conditions"].items():
        c, k = r[CHAOS_VARIANT], r.get("clean", {})
        lo, hi = r["first_injection_delay_range"]
        first = "at step 1" if r["trigger"] == "step" else f"{lo:g}-{hi:g}"
        ci = c["exposure_ci95"]
        pred = c.get("predicted_exposure")
        lag = c.get("injection_to_next_step_s")
        pred_s = "-" if pred is None else f"{pred:.2f}"
        replay_s = ("-" if "replay_agreement" not in c
                    else "{}/{}".format(c["replay_agreement"], c["runs"]))
        lag_s = "-" if lag is None else "{:.2f}-{:.2f}".format(lag["min"], lag["max"])
        lines.append(
            f"| {name} | {r['trigger']} | {first} | {r['min_step_interval_seconds']:g} | "
            f"{c['runs']} | {c['with_injection']} | {c['disrupted']} | "
            f"{c['exposure']:.2f} [{ci[0]:.2f}, {ci[1]:.2f}] | "
            f"{pred_s} | {c['median_last_step_s']} | {lag_s} | "
            f"{replay_s} | "
            f"{k.get('with_injection', 0)}/{k.get('runs', 0)} |")
    (args.out / f"{stem}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
