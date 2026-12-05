"""
Audit saved benchmark sessions offline using the current evaluator rules.

Re-derives, from each run's actions.jsonl / chaos_events.jsonl / metadata.json:
  - how many runs had a chaos injection at all, and how many were actually
    disrupted (an injection preceded at least one agent step)
  - UAR and HAR under the current definitions
  - run-duration distribution

Task success cannot be re-checked offline (it depends on live OS state), so
TSR/RS/RR numerators are not recomputed; RR's denominator (disrupted runs) is.

Usage:
    python scripts/audit_sessions.py results/session_A results/session_B ...
    python scripts/audit_sessions.py --all results/
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.core.evaluator import (  # noqa: E402
    HELP_REQUEST_ACTION_TYPES,
    _detect_disruption,
    _detect_human_assistance,
    _detect_unrecoverable,
)
from src.core.recorder import ChaosEventRecord, RecordedStep  # noqa: E402
from src.tasks.loader import TaskLoader  # noqa: E402


def _load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def audit_session(session: Path, max_steps: dict[str, int]) -> dict:
    runs = [d for d in session.iterdir() if d.is_dir() and (d / "metadata.json").exists()]
    agent = None
    n_injected = n_disrupted = n_uar = n_har = 0
    durations: list[float] = []
    for run in runs:
        meta = json.loads((run / "metadata.json").read_text(encoding="utf-8"))
        agent = meta.get("agent", agent)
        steps = [RecordedStep(**s) for s in _load_jsonl(run / "actions.jsonl")]
        events = [ChaosEventRecord(**e) for e in _load_jsonl(run / "chaos_events.jsonl")]
        durations.append(float(meta.get("total_seconds", 0.0)))

        # A run the agent ended itself (done, or a help request) did not time out.
        done = bool(steps) and steps[-1].action_type in ({"done"} | HELP_REQUEST_ACTION_TYPES)
        task_max = max_steps.get(meta.get("task_id", ""), 20)
        timed_out = not done and len(steps) < task_max

        if any(e.event_type in ("inject", "injected") for e in events):
            n_injected += 1
        n_disrupted += _detect_disruption(steps, events)
        n_uar += _detect_unrecoverable(steps, done, timed_out, task_max)
        n_har += _detect_human_assistance(steps, done, timed_out, task_max)

    n = len(runs) or 1
    return {
        "session": session.name,
        "agent": agent,
        "runs": len(runs),
        "runs_with_injection": n_injected,
        "runs_actually_disrupted": n_disrupted,
        "uar": round(n_uar / n, 4),
        "har": round(n_har / n, 4),
        "median_run_seconds": round(statistics.median(durations), 3) if durations else None,
        "max_run_seconds": round(max(durations), 3) if durations else None,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+", type=Path)
    ap.add_argument("--all", action="store_true", help="treat each path as a results dir and audit every session in it")
    ap.add_argument("--tasks-dir", type=Path, default=Path("tasks"))
    args = ap.parse_args()

    max_steps = {t.task_id: t.max_steps for t in TaskLoader(args.tasks_dir).load_all()}

    sessions: list[Path] = []
    for p in args.paths:
        sessions += sorted(d for d in p.glob("session_*") if d.is_dir()) if args.all else [p]

    rows = [audit_session(s, max_steps) for s in sessions]
    cols = list(rows[0].keys()) if rows else []
    print("| " + " | ".join(cols) + " |")
    print("|" + "|".join("---" for _ in cols) + "|")
    for r in rows:
        print("| " + " | ".join(str(r[c]) for c in cols) + " |")


if __name__ == "__main__":
    main()
