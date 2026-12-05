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


def _summarise(session: Path) -> dict:
    rows = {"clean": [], CHAOS_VARIANT: []}
    for run in sorted(d for d in session.iterdir() if (d / "metadata.json").exists()):
        meta = json.loads((run / "metadata.json").read_text(encoding="utf-8"))
        steps = [RecordedStep(**s) for s in _load_jsonl(run / "actions.jsonl")]
        events = [ChaosEventRecord(**e) for e in _load_jsonl(run / "chaos_events.jsonl")]
        injected = any(e.event_type in ("inject", "injected") for e in events)
        rows.setdefault(meta["variant"], []).append({
            "injected": injected,
            "disrupted": _detect_disruption(steps, events),
            "seconds": float(meta.get("total_seconds", 0.0)),
        })
    out = {}
    for variant, rs in rows.items():
        n = len(rs)
        out[variant] = {
            "runs": n,
            "with_injection": sum(r["injected"] for r in rs),
            "disrupted": sum(r["disrupted"] for r in rs),
            "exposure": round(sum(r["disrupted"] for r in rs) / n, 4) if n else None,
            "median_seconds": round(statistics.median(r["seconds"] for r in rs), 2) if n else None,
        }
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--out", type=Path, default=Path("results/exposure_experiment"))
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--conditions", default=",".join(CONDITIONS))
    ap.add_argument("--reuse", action="store_true",
                    help="summarise an existing complete session (one with metrics.json) "
                         "for a condition instead of rerunning it")
    args = ap.parse_args()
    logging.basicConfig(level=logging.WARNING)
    args.out.mkdir(parents=True, exist_ok=True)

    summary: dict = {"tasks": CALC_TASKS, "reps": args.reps, "seed": args.seed,
                     "agent": "noop", "chaos_module": "popup_spawner", "conditions": {}}
    for name in args.conditions.split(","):
        trigger, first_delay, interval = CONDITIONS[name]
        done = sorted((args.out / name).glob("session_*/metrics.json"))
        if args.reuse and done:
            session = done[-1].parent
            res = _summarise(session)
            res.update({"trigger": trigger, "first_injection_delay_range": list(first_delay),
                        "min_step_interval_seconds": interval, "session": session.name,
                        "wall_seconds": None, "reused": True})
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
        res = _summarise(session)
        res.update({"trigger": trigger, "first_injection_delay_range": list(first_delay),
                    "min_step_interval_seconds": interval, "session": session.name,
                    "wall_seconds": round(time.time() - started, 1)})
        summary["conditions"][name] = res
        c = res[CHAOS_VARIANT]
        print(f"{name:15s} exposure {c['disrupted']}/{c['runs']}  median run {c['median_seconds']} s", flush=True)

    (args.out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    lines = ["| Condition | Trigger | First injection (s) | Step interval (s) | Chaos runs | "
             "With injection | Exposed | Exposure | Median run (s) | Clean runs with injection |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for name, r in summary["conditions"].items():
        c, k = r[CHAOS_VARIANT], r.get("clean", {})
        lo, hi = r["first_injection_delay_range"]
        first = "at step 1" if r["trigger"] == "step" else f"{lo:g}-{hi:g}"
        lines.append(f"| {name} | {r['trigger']} | {first} | {r['min_step_interval_seconds']:g} | "
                     f"{c['runs']} | {c['with_injection']} | {c['disrupted']} | {c['exposure']:.2f} | "
                     f"{c['median_seconds']} | {k.get('with_injection', 0)}/{k.get('runs', 0)} |")
    (args.out / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
