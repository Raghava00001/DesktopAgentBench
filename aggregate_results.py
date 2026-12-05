"""
DesktopAgentBench — Task-Agnostic Results Aggregator

Scans the results/ directory, loads metrics for each agent,
groups tasks by category, computes statistics, tests hypotheses,
and generates a publication-ready report with markdown tables.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from src.metrics.reporter import is_current_session  # noqa: E402


def fmt(val, digits: int = 4) -> str:
    """Format a metric; None/NaN (metric undefined, e.g. RR with no disrupted runs) -> 'n/a'."""
    if val is None or (isinstance(val, float) and val != val):
        return "n/a"
    return f"{val:.{digits}f}"


def _defined(*vals):
    """Drop undefined (None) metric values before comparisons."""
    return [v for v in vals if v is not None]


def load_task_categories(tasks_dir: Path) -> dict[str, str]:
    """Dynamically load task_id -> category mapping from task definitions."""
    mapping = {}
    for path in tasks_dir.rglob("*.json"):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
                if "task_id" in data and "category" in data:
                    mapping[data["task_id"]] = data["category"]
        except Exception as e:
            print(f"Warning: Failed to load task definition {path}: {e}")
    return mapping

def find_latest_sessions(results_dir: Path, expected_tasks: int) -> dict[str, Path]:
    """Latest current (metrics v2) session per agent that covers the full corpus."""
    agent_sessions: dict[str, tuple[float, Path]] = {}
    
    if not results_dir.exists():
        print("ERROR: Results directory does not exist.", file=sys.stderr)
        sys.exit(1)
        
    for p in results_dir.iterdir():
        if p.is_dir() and p.name.startswith("session_"):
            metrics_path = p / "metrics.json"
            if not metrics_path.exists():
                print(f"REPORT: Invalid session {p.name} - 'metrics.json' is missing. Skipping.", file=sys.stderr)
                continue
                
            try:
                with open(metrics_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                
                if not is_current_session(data):
                    print(f"REPORT: Withdrawn pre-v2 session {p.name} (see docs/V1_RESULTS_WITHDRAWN.md). Skipping.")
                    continue

                agent = data.get("agent_name")
                if not agent:
                    print(f"REPORT: Invalid session {p.name} - 'agent_name' is missing in 'metrics.json'. Skipping.", file=sys.stderr)
                    continue
                    
                total_tasks = data.get("total_tasks", 0)
                if total_tasks != expected_tasks:
                    print(f"REPORT: Incomplete session {p.name} for agent '{agent}' has {total_tasks} tasks (expected {expected_tasks}). Skipping.")
                    continue
                    
                mtime = metrics_path.stat().st_mtime
                if agent not in agent_sessions or mtime > agent_sessions[agent][0]:
                    agent_sessions[agent] = (mtime, p)
            except Exception as e:
                print(f"REPORT: Invalid session {p.name} - failed to parse metrics: {e}. Skipping.", file=sys.stderr)
        
    return {agent: path for agent, (_, path) in agent_sessions.items()}

def main():
    results_dir = Path("results")
    tasks_dir = Path("tasks")
    
    # Load task categories
    task_categories = load_task_categories(tasks_dir)
    print(f"Loaded {len(task_categories)} task category mappings.")
    
    # Find latest sessions per agent
    sessions = find_latest_sessions(results_dir, expected_tasks=len(task_categories))
    print(f"Discovered latest sessions: {list(sessions.keys())}")
    
    if not sessions:
        print("ERROR: No current (metrics v2) full-corpus sessions found. v1 sessions are withdrawn; "
              "see docs/V1_RESULTS_WITHDRAWN.md.", file=sys.stderr)
        sys.exit(1)

    # Load session metrics
    metrics: dict[str, dict] = {}
    for agent, path in sessions.items():
        with open(path / "metrics.json", "r", encoding="utf-8") as f:
            metrics[agent] = json.load(f)
            
    # List of metrics to compare
    metric_keys = ["tsr", "rs", "rr", "uar", "har", "lhdi", "its"]
    
    # 1. OVERALL METRICS TABLE
    overall_table = [
        "| Agent | TSR (Success Rate) ↑ | RS (Robustness) ↑ | RR (Recovery) ↑ | UAR (Unrecoverable) ↓ | HAR (Human Help) ↓ | LHDI (Latent Harm) ↓ | ITS (Throughput) ↑ |",
        "|-------|----------------------|-------------------|------------------|-----------------------|--------------------|----------------------|--------------------|"
    ]
    for agent in sorted(metrics.keys()):
        data = metrics[agent]
        row = [f"**{agent}**"]
        for key in metric_keys:
            val = data.get(key, {}).get("value", 0.0)
            if key == "its":
                row.append(fmt(val, 6))
            elif key == "rr":
                row.append(f"{fmt(val)} (n={data.get('rr', {}).get('n', '?')})")
            else:
                row.append(fmt(val))
        overall_table.append("| " + " | ".join(row) + " |")
        
    # 2. PER-CHAOS BREAKDOWN TABLE
    # Determine all unique chaos variants across the agents
    all_variants = set()
    for agent, data in metrics.items():
        for key in metric_keys:
            per_var = data.get(key, {}).get("per_variant", {})
            all_variants.update(per_var.keys())
            
    sorted_variants = sorted(list(all_variants))
    # Standardize names for columns
    headers = ["Agent"] + [f"{v.replace('_', ' ').title()} TSR" for v in sorted_variants]
    chaos_table = [
        "| " + " | ".join(headers) + " |",
        "|" + "|".join(["---"] * len(headers)) + "|"
    ]
    for agent in sorted(metrics.keys()):
        data = metrics[agent]
        per_var_tsr = data.get("tsr", {}).get("per_variant", {})
        per_var_n = data.get("tsr", {}).get("per_variant_n", {})
        row = [f"**{agent}**"]
        for v in sorted_variants:
            val = per_var_tsr.get(v)
            n = per_var_n.get(v)
            row.append(fmt(val) + (f" (n={n})" if n is not None else ""))
        chaos_table.append("| " + " | ".join(row) + " |")
        
    # 3. PER-CATEGORY BREAKDOWN TABLE
    # Determine all unique categories dynamically
    categories = sorted(set(task_categories.values()))
    cat_headers = ["Agent"] + [f"{cat.replace('_', ' ').title()} TSR" for cat in categories]
    cat_table = [
        "| " + " | ".join(cat_headers) + " |",
        "|" + "|".join(["---"] * len(cat_headers)) + "|"
    ]
    
    # We need to compute category TSR for each agent.
    # In each session, data["per_task_results"] maps task_id -> {"tsr": float}
    for agent in sorted(metrics.keys()):
        data = metrics[agent]
        per_task = data.get("per_task_results", {})
        
        # Group task TSRs by category
        cat_tsrs: dict[str, list[float]] = {cat: [] for cat in categories}
        for task_id, task_res in per_task.items():
            cat = task_categories.get(task_id)
            if cat in cat_tsrs:
                cat_tsrs[cat].append(task_res.get("tsr", 0.0))
                
        row = [f"**{agent}**"]
        for cat in categories:
            vals = cat_tsrs[cat]
            avg_tsr = sum(vals) / len(vals) if vals else 0.0
            row.append(f"{fmt(avg_tsr)}")
        cat_table.append("| " + " | ".join(row) + " |")
        
    # Write publication-ready report
    report_lines = [
        "# DesktopAgentBench — Empirical Evaluation Report",
        "",
        "This report aggregates metrics-v2 sessions across the task corpus and groups tasks by category.",
        "",
        "## 1. Core Metrics Comparison Summary",
        "",
        "The following table compares the 7 core metrics computed across all runs in the matrix evaluation.",
        ""
    ] + overall_table + [
        "",
        "## 2. Disruption Profile Breakdown (TSR)",
        "",
        "The table below breaks down the Task Success Rate (TSR) across clean runs, isolated chaos modules, and combined chaos profiles.",
        ""
    ] + chaos_table + [
        "",
        "## 3. Dynamic Category Performance (TSR)",
        "",
        "The table below shows the average success rate (TSR) grouped dynamically by application category.",
        ""
    ] + cat_table + [
        "",
        "## 4. Interpretation",
        "",
        "Hypotheses and conclusions are not generated automatically. Interpret these tables in the paper, "
        "together with per-variant exposure rates from `scripts/audit_sessions.py` and the `n` shown in each cell. "
        "Scripted fixtures (noop, random, rule, scripted_*) validate the harness only and must not be ranked as agents.",
        ""
    ] + [
        "",
        "## 5. Statistical Release Metadata",
        *[f"- **{agent.title()} Session Path:** {path}" for agent, path in sorted(sessions.items())],
        *[
            f"- **{agent} environment:** "
            + ", ".join(f"{k}={metrics[agent].get('environment', {}).get(k)}"
                        for k in ("os", "screen", "harness_git_commit", "config_hash", "base_seed",
                                  "chaos_trigger_mode"))
            for agent in sorted(sessions)
        ],
        "- **Metrics version:** 2 (v1 sessions excluded; see docs/V1_RESULTS_WITHDRAWN.md)."
    ]
    
    report_content = "\n".join(report_lines)
    report_path = results_dir / "evaluation_report.md"
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(report_content)
        
    print(f"Successfully generated dynamic evaluations report at {report_path.resolve()}")

if __name__ == "__main__":
    main()
