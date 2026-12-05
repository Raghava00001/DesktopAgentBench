"""
Run the benchmark matrix for several agents, one `bench.py run` per agent.

By default this runs the harness's calibration and fixture agents (no-op,
random, rule-based and the three scripted fixtures). They exercise the harness
and metrics; they are NOT real agents, and their numbers say nothing about any
real system (see docs/V1_RESULTS_WITHDRAWN.md).

The Claude reference agents (claude_cua, claude_a11y) are never run by default:
they need an API key, cost money, and take control of the mouse and keyboard.
Run them on purpose, in a VM, following docs/EXPERIMENT_PLAN.md:

    python scripts/run_matrix.py --agents noop,claude_cua,claude_a11y --reps 3

Stops at the first agent whose run fails and exits with its return code.

Usage:
    python scripts/run_matrix.py [--agents a,b,...] [--reps N] [--split dev]
                                 [--chaos-trigger step|timed] [--dry-run]
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

CALIBRATION_AGENTS = ["noop", "random", "rule",
                      "scripted_focus_aware", "scripted_coordinate", "scripted_parser"]
REAL_AGENTS = {"claude_cua", "claude_a11y"}
ROOT = Path(__file__).resolve().parent.parent


def build_command(agent: str, reps: int, split: str, trigger: str) -> list[str]:
    return [sys.executable, "bench.py", "run", "--agent", f"builtin:{agent}",
            "--split", split, "--repetitions", str(reps), "--chaos-trigger", trigger]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--agents", default=",".join(CALIBRATION_AGENTS),
                    help="comma-separated agent names (default: calibration and fixture agents)")
    ap.add_argument("--reps", type=int, default=1, help="repetitions per variant (default 1)")
    ap.add_argument("--split", default="dev", help="task split (default dev)")
    ap.add_argument("--chaos-trigger", choices=["step", "timed"], default="step",
                    help="chaos trigger mode (default step, which guarantees exposure)")
    ap.add_argument("--dry-run", action="store_true", help="print the commands and exit")
    args = ap.parse_args(argv)

    agents = [a.strip() for a in args.agents.split(",") if a.strip()]
    real = sorted(REAL_AGENTS.intersection(agents))
    if real:
        print(f"NOTE: real agents requested ({', '.join(real)}). They send real input to "
              "this desktop and call the Claude API; run them in a VM "
              "(docs/EXPERIMENT_PLAN.md).", file=sys.stderr)

    for agent in agents:
        cmd = build_command(agent, args.reps, args.split, args.chaos_trigger)
        print(f"\n=== {agent}: {' '.join(cmd[1:])}", flush=True)
        if args.dry_run:
            continue
        started = time.time()
        rc = subprocess.run(cmd, cwd=ROOT).returncode
        print(f"=== {agent}: exit {rc} after {time.time() - started:.1f} s", flush=True)
        if rc != 0:
            print(f"Stopping: agent '{agent}' failed.", file=sys.stderr)
            return rc
    print("\nDry run: nothing was executed." if args.dry_run else "\nAll agents completed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
