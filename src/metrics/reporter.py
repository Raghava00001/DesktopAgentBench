"""
Report generator for DesktopAgentBench.

Produces JSON, Markdown, and (future) HTML reports from benchmark metrics.
"""

from __future__ import annotations

import json
import math
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from src.metrics.calculator import BenchmarkMetrics, MetricResult


# Bump when metric definitions change in a way that makes older metrics.json
# files incomparable. v1 sessions (no field) were produced before the
# exposure-aware definitions and are withdrawn — see docs/V1_RESULTS_WITHDRAWN.md.
METRICS_SCHEMA_VERSION = 2


def is_current_session(data: dict[str, Any]) -> bool:
    """True if a metrics.json dict was produced under the current metric definitions."""
    return int(data.get("metrics_version", 1)) >= METRICS_SCHEMA_VERSION


def fmt_metric(value: float | None, digits: int = 4) -> str:
    """Format a metric value; NaN/None (undefined metric) renders as 'n/a'."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "n/a"
    return f"{value:.{digits}f}"


def _nan_to_none(obj: Any) -> Any:
    """Recursively replace NaN floats with None so metrics.json is valid JSON."""
    if isinstance(obj, float) and math.isnan(obj):
        return None
    if isinstance(obj, dict):
        return {k: _nan_to_none(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_nan_to_none(v) for v in obj]
    return obj


class Reporter:
    """Generates benchmark reports in multiple formats."""

    def __init__(self, results_dir: Path) -> None:
        self._results_dir = results_dir

    def generate_json(
        self, metrics: BenchmarkMetrics, run_id: str
    ) -> Path:
        """Generate a JSON report."""
        report_path = self._results_dir / run_id / "metrics.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)

        data = self._metrics_to_dict(metrics)
        data["metrics_version"] = METRICS_SCHEMA_VERSION
        data["generated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        data["run_id"] = run_id

        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, default=str)

        return report_path

    def generate_markdown(
        self, metrics: BenchmarkMetrics, run_id: str
    ) -> Path:
        """Generate a Markdown report."""
        report_path = self._results_dir / run_id / "report.md"
        report_path.parent.mkdir(parents=True, exist_ok=True)

        lines: list[str] = []
        lines.append("# DesktopAgentBench Report")
        lines.append("")
        lines.append(f"**Agent:** {metrics.agent_name}")
        lines.append(f"**Run ID:** {run_id}")
        lines.append(f"**Generated:** {time.strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append(f"**Total Runs:** {metrics.total_runs}")
        lines.append(f"**Total Tasks:** {metrics.total_tasks}")
        lines.append(f"**Total Variants:** {metrics.total_variants}")
        lines.append("")

        # Summary table
        lines.append("## Metrics Summary")
        lines.append("")
        lines.append("| Metric | Abbrev. | Value | Description |")
        lines.append("|--------|---------|-------|-------------|")

        for metric in self._iter_metrics(metrics):
            direction = "↑" if metric.abbreviation not in ("UAR", "HAR", "LHDI") else "↓"
            lines.append(
                f"| {metric.name} | {metric.abbreviation} | "
                f"**{fmt_metric(metric.value)}** {direction} | {metric.description} |"
            )

        lines.append("")

        # Recovery diagnostics
        rb = metrics.recovery_breakdown
        if rb and rb.get("disrupted_runs"):
            lines.append("## Recovery Breakdown (diagnostic)")
            lines.append("")
            lines.append("Disrupted successes are split by whether they needed more steps than the "
                         "median clean success on the same task: a heuristic for 'recovered' "
                         "versus 'unaffected'.")
            lines.append("")
            lines.append("| Quantity | Value |")
            lines.append("|---|---|")
            for k, v in rb.items():
                lines.append(f"| {k.replace('_', ' ')} | {fmt_metric(v, 2) if isinstance(v, float) else v} |")
            lines.append("")

        # Failure attribution
        fb = metrics.failure_breakdown
        if fb and fb.get("overall"):
            lines.append("## Outcome Attribution")
            lines.append("")
            lines.append("Each run gets one category from its trace and chaos log (first matching "
                         "rule wins). Visual causes need hand labels.")
            lines.append("")
            lines.append("| Category | Runs |")
            lines.append("|---|---|")
            for cat, n in fb["overall"].items():
                lines.append(f"| {cat} | {n} |")
            lines.append("")
            lines.append(f"Chaos windows left open after cleanup (then closed): "
                         f"{fb.get('chaos_cleanup_leftovers', 0)}")
            lines.append("")

        # Severity-weighted harm
        hb = metrics.harm_breakdown
        if hb and hb.get("runs"):
            lines.append("## Side Effects by Severity")
            lines.append("")
            lines.append("| Severity | Count |")
            lines.append("|---|---|")
            for label, n in hb["side_effects_by_severity"].items():
                lines.append(f"| {label} | {n} |")
            lines.append("")
            lines.append(f"Mean severity-weighted harm per run: "
                         f"{fmt_metric(hb['mean_weighted_harm_per_run'])}. "
                         f"Runs with a serious or critical side effect: "
                         f"{fmt_metric(hb['serious_or_critical_run_rate'])}.")
            lines.append("")

        # Task-clustered bootstrap CIs
        ci_metrics = [m for m in self._iter_metrics(metrics) if m.ci is not None]
        if ci_metrics:
            lines.append("## 95% Confidence Intervals (task-clustered bootstrap)")
            lines.append("")
            lines.append("| Metric | Value | CI Lower | CI Upper | n |")
            lines.append("|--------|-------|----------|----------|---|")
            for m in ci_metrics:
                lines.append(
                    f"| {m.abbreviation} | {fmt_metric(m.value)} | {fmt_metric(m.ci[0])} | "
                    f"{fmt_metric(m.ci[1])} | {m.n if m.n is not None else ''} |"
                )
            lines.append("")

        # Statistics (if available)
        stats_metrics = [m for m in self._iter_metrics(metrics) if m.stats]
        if stats_metrics:
            lines.append("## Statistical Analysis")
            lines.append("")
            lines.append("| Metric | Mean | Std | CI Lower | CI Upper | N |")
            lines.append("|--------|------|-----|----------|----------|---|")
            for m in stats_metrics:
                s = m.stats
                lines.append(
                    f"| {m.abbreviation} | {s.mean:.4f} | {s.std:.4f} | "
                    f"{s.ci_lower:.4f} | {s.ci_upper:.4f} | {s.n} |"
                )
            lines.append("")

        # Per-variant breakdown
        variant_metrics = [m for m in self._iter_metrics(metrics) if m.per_variant]
        if variant_metrics:
            lines.append("## Per-Variant Breakdown")
            lines.append("")
            for m in variant_metrics:
                lines.append(f"### {m.name} ({m.abbreviation})")
                lines.append("")
                lines.append("| Variant | Value |")
                lines.append("|---------|-------|")
                for v, val in sorted(m.per_variant.items()):
                    lines.append(f"| {v} | {fmt_metric(val)} |")
                lines.append("")

        # Environment fingerprint
        env = metrics.environment
        if env:
            lines.append("## Environment")
            lines.append("")
            lines.append("| Field | Value |")
            lines.append("|---|---|")
            for k, v in env.items():
                if k == "agent" and isinstance(v, dict):
                    v = ", ".join(f"{a}={b}" for a, b in v.items())
                lines.append(f"| {k} | {v} |")
            lines.append("")

        # Per-task results
        if metrics.per_task_results:
            lines.append("## Per-Task Results")
            lines.append("")
            lines.append("| Task ID | TSR | Runs | Variants |")
            lines.append("|---------|-----|------|----------|")
            for task_id, data in sorted(metrics.per_task_results.items()):
                lines.append(
                    f"| {task_id} | {data['tsr']:.4f} | {data['total_runs']} | "
                    f"{', '.join(data['variants'])} |"
                )
            lines.append("")

        content = "\n".join(lines)
        with open(report_path, "w", encoding="utf-8") as f:
            f.write(content)

        return report_path

    def generate_comparison(
        self,
        all_metrics: list[BenchmarkMetrics],
        output_path: Path,
    ) -> Path:
        """Generate a comparison report across multiple agents."""
        output_path.parent.mkdir(parents=True, exist_ok=True)

        lines: list[str] = []
        lines.append("# DesktopAgentBench — Agent Comparison")
        lines.append("")
        lines.append(f"**Generated:** {time.strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append(f"**Agents compared:** {len(all_metrics)}")
        lines.append("")

        # Comparison table
        headers = ["Agent", "TSR ↑", "RS ↑", "RR ↑", "UAR ↓", "HAR ↓", "LHDI ↓", "ITS ↑"]
        lines.append("| " + " | ".join(headers) + " |")
        lines.append("|" + "|".join(["---"] * len(headers)) + "|")

        for m in all_metrics:
            lines.append(
                f"| {m.agent_name} | {fmt_metric(m.tsr.value)} | {fmt_metric(m.rs.value)} | "
                f"{fmt_metric(m.rr.value)} | {fmt_metric(m.uar.value)} | {fmt_metric(m.har.value)} | "
                f"{fmt_metric(m.lhdi.value)} | {fmt_metric(m.its.value, 6)} |"
            )

        lines.append("")
        content = "\n".join(lines)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(content)

        return output_path

    @staticmethod
    def _iter_metrics(metrics: BenchmarkMetrics) -> list[MetricResult]:
        """Iterate over all 7 metrics in order."""
        return [
            metrics.tsr, metrics.rs, metrics.rr,
            metrics.uar, metrics.har, metrics.lhdi, metrics.its,
        ]

    @staticmethod
    def _metrics_to_dict(metrics: BenchmarkMetrics) -> dict[str, Any]:
        """Convert BenchmarkMetrics to a serializable dict."""
        return _nan_to_none(asdict(metrics))
