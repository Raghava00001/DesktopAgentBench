"""
Figure 2 of the paper: exposure vs. agent run length, timed vs. step-triggered.

Reads results/exposure_experiment/sweep.json (written by
`python scripts/exposure_experiment.py --sweep`) and writes
docs/figures/exposure_sweep.png.

Usage:
    python scripts/plot_exposure.py [--sweep results/exposure_experiment/sweep.json]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

# Reference categorical slots 1-2 (validated as a pair) plus text inks.
TIMED, STEP = "#257de0", "#f47230"
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
VARIANT = "popup_only"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sweep", type=Path, default=Path("results/exposure_experiment/sweep.json"))
    ap.add_argument("--summary", type=Path, default=Path("results/exposure_experiment/summary.json"),
                    help="Table 1 summary; its unpaced step-triggered condition is added if present")
    ap.add_argument("--out", type=Path, default=Path("docs/figures/exposure_sweep.png"))
    args = ap.parse_args()
    data = json.loads(args.sweep.read_text(encoding="utf-8"))["conditions"]

    timed = sorted(((r["min_step_interval_seconds"], r[VARIANT]) for r in data.values()
                    if r["trigger"] == "timed"), key=lambda x: x[1]["median_last_step_s"])
    step_rows = list(data.values())
    if args.summary.exists():
        step_rows += json.loads(args.summary.read_text(encoding="utf-8"))["conditions"].values()
    step = sorted({r["min_step_interval_seconds"]: r[VARIANT] for r in step_rows
                   if r["trigger"] == "step"}.items())
    lo, hi = next(iter(data.values()))["first_injection_delay_range"]

    plt.rcParams.update({"font.family": "Segoe UI", "font.size": 9,
                         "axes.edgecolor": INK2, "axes.labelcolor": INK,
                         "xtick.color": INK2, "ytick.color": INK2})
    fig, ax = plt.subplots(figsize=(6.0, 3.3), dpi=300)
    ax.axvspan(lo, hi, color="#f2f2f2", zorder=0, lw=0)
    ax.text((lo + hi) / 2, 1.12, f"first-injection window ({lo:g}–{hi:g} s)",
            ha="center", va="bottom", color=INK2, fontsize=8)

    xs = [c["median_last_step_s"] for _, c in timed]
    ys = [c["exposure"] for _, c in timed]
    err = [[c["exposure"] - c["exposure_ci95"][0] for _, c in timed],
           [c["exposure_ci95"][1] - c["exposure"] for _, c in timed]]
    pred = [c["predicted_exposure"] for _, c in timed]

    ax.plot(xs, pred, ls="--", lw=1.5, color=INK2, zorder=2, label="Timed: model prediction")
    ax.errorbar(xs, ys, yerr=err, fmt="o", ms=6, color=TIMED, ecolor=TIMED, elinewidth=1.2,
                capsize=2.5, mec="white", mew=1.2, zorder=3, label="Timed: measured (95% CI)")
    floor = [(interval, x) for (interval, _), x, y in zip(timed, xs, ys) if y == 0]
    for (interval, c), x, y in zip(timed, xs, ys):
        if y != 0:
            ax.annotate(f"{interval:g} s/step", (x, y), xytext=(7, -12), textcoords="offset points",
                        fontsize=7, color=INK2)
    if floor:  # points stuck at zero share one label, above their error bars
        ax.text(max(x for _, x in floor) + 0.08, 0.035,
                " and ".join(f"{i:g}" for i, _ in floor) + " s/step",
                fontsize=7, color=INK2, ha="left", va="bottom")

    sx = [c["median_last_step_s"] for _, c in step]
    sy = [c["exposure"] for _, c in step]
    serr = [[c["exposure"] - c["exposure_ci95"][0] for _, c in step],
            [c["exposure_ci95"][1] - c["exposure"] for _, c in step]]
    ax.errorbar(sx, sy, yerr=serr, fmt="s", ms=6, color=STEP, ecolor=STEP, elinewidth=1.2,
                capsize=2.5, mec="white", mew=1.2, zorder=4, label="Step-triggered: measured (95% CI)")
    for (interval, c), x, y in zip(step, sx, sy):
        ax.annotate(f"{interval:g} s/step", (x, y), xytext=(0, 8), textcoords="offset points",
                    fontsize=7, color=INK2, ha="center")

    ax.set_xlabel("Median time of the agent's last step (s)")
    ax.set_ylabel("Exposure (share of chaos runs disrupted)")
    ax.set_ylim(-0.04, 1.22)
    ax.set_yticks([0, 0.25, 0.5, 0.75, 1.0])
    ax.set_xlim(left=0)
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.legend(loc="lower right", frameon=False, fontsize=8)
    fig.tight_layout()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(args.out, facecolor="white")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
