"""
Paired comparison of agents across v2 sessions.

For every pair of sessions, pairs the per-task TSR on the tasks both sessions
ran, applies a two-sided Wilcoxon signed-rank test (Pratt zero handling), and
Holm-corrects the p-values across all comparisons.

Usage:
    python scripts/compare_agents.py results/session_A results/session_B [...]
    python scripts/compare_agents.py --baseline results/session_A results/session_B ...
"""

from __future__ import annotations

import argparse
import itertools
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.metrics.reporter import is_current_session  # noqa: E402
from src.metrics.statistics import holm_correction, paired_wilcoxon  # noqa: E402


def load_session(path: Path) -> tuple[str, dict[str, float]]:
    data = json.loads((path / "metrics.json").read_text(encoding="utf-8"))
    if not is_current_session(data):
        raise SystemExit(f"{path.name}: pre-v2 session (withdrawn); refusing to compare")
    per_task = {t: float(v["tsr"]) for t, v in data.get("per_task_results", {}).items()}
    return data.get("agent_name", path.name), per_task


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sessions", nargs="+", type=Path)
    ap.add_argument("--baseline", type=Path, default=None,
                    help="Compare every session only against this one")
    ap.add_argument("--alpha", type=float, default=0.05)
    args = ap.parse_args(argv)

    paths = ([args.baseline] if args.baseline else []) + list(args.sessions)
    loaded = {p: load_session(p) for p in paths}
    if args.baseline:
        pairs = [(args.baseline, p) for p in args.sessions if p != args.baseline]
    else:
        pairs = list(itertools.combinations(args.sessions, 2))
    if not pairs:
        print("Need at least two sessions.")
        return 1

    rows = []
    for a, b in pairs:
        name_a, tsr_a = loaded[a]
        name_b, tsr_b = loaded[b]
        common = sorted(set(tsr_a) & set(tsr_b))
        res = paired_wilcoxon([tsr_a[t] for t in common], [tsr_b[t] for t in common])
        rows.append((name_a, name_b, res))

    adjusted = holm_correction([r[2].p_value for r in rows])
    print(f"{'A':<22} {'B':<22} {'tasks':>5} {'mean(B-A)':>10} {'95% CI':>18} "
          f"{'p':>8} {'p_holm':>8}  sig")
    for (name_a, name_b, res), p_adj in zip(rows, adjusted):
        ci = f"[{res.ci_diff[0]:+.3f}, {res.ci_diff[1]:+.3f}]"
        sig = "*" if p_adj < args.alpha else ""
        print(f"{name_a:<22} {name_b:<22} {res.n_pairs:>5} {res.mean_diff:>+10.3f} {ci:>18} "
              f"{res.p_value:>8.4f} {p_adj:>8.4f}  {sig}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
