# Experiment Plan: Screenshot vs Accessibility-Tree Agents under Disruption

*Pre-registered on 2026-12-04, before any real-agent run. Report the runs below in a new results section of `docs/research_paper.md` (the protocol is summarised in §8). If you deviate from this plan, record the deviation here with a date. Don't edit the plan silently after results are in.*

## 1. Question

Does access to UI Automation structure make a desktop agent more resilient to environmental disruption than acting from screenshots alone, **with the model held fixed**?

This is a hypothesis to test, not a result to assume. A null result ("no measurable difference at this sample size") is a publishable finding and will be reported as such.

## 2. Agents

| ID | Adapter | Observation | Action space |
|---|---|---|---|
| A | `claude_cua` | screenshot (scaled to fit 1280×800) | computer-use toolset (pixel coordinates) |
| B | `claude_a11y` | UIA tree of the foreground window (≤ 300 elements) | `click_element`, `type_text`, `press_keys`, `scroll`, `wait` |
| C | `noop` | — | waits, then `done` (calibration only) |

A and B use the same model (`DAB_CLAUDE_MODEL`), effort (`DAB_CLAUDE_EFFORT`) and step budget. Record the model ID that actually served each run; it's in the per-run agent state. If server-side fallbacks served any run, report how many. You may also rerun with `DAB_CLAUDE_FALLBACKS=0` so each agent uses a single model.

## 3. Conditions

All 52 dev tasks, with step-triggered chaos at step 1 (`--chaos-trigger step`):

- **clean**: no disruption;
- **isolated**: popup, focus_steal, delay, resize, notification, uac and scroll_hide, where each task is compatible;
- **combined**: moderate and severe (several simultaneous disruptions).

Use k = 3 repetitions (5 if budget allows) and `base_seed: 2026`, so chaos choices are reproducible. Run the no-op agent under the same conditions.

## 4. Environment

Use a disposable Windows 11 VM restored from the same checkpoint before each agent's session (`scripts/run_in_hyperv.ps1`, or any snapshot tool), at 1920×1080 and **100% scaling**. The harness host used so far runs at 125%; don't mix scalings within a comparison. Every session's `metrics.json` records its `environment` fingerprint: OS build, resolution and scaling, CPU, RAM, git commit, config hash and agent metadata. Cite it in the paper.

## 5. Primary and secondary outcomes

**Primary:** TSR per condition, and RS (matched tasks). A vs B, using a paired Wilcoxon test over tasks with Holm correction (`scripts/compare_agents.py`) and task-clustered 95% bootstrap CIs.

**Secondary:** RR with $n_D$, the recovery breakdown (successes with vs without step overhead), UAR, HAR, LHDI (after subtracting the no-op calibration), ITS, and tokens and cost per run.

**Exploratory (labelled as such):** per-category TSR, per-module RS, and the failure taxonomy (Section 6, step 5).

## 6. Metric validation — required before interpreting any metric

A metric only counts as valid in the paper if it passes its check on the real runs. Report each check's outcome, including failures.

| Metric | Validity check on real runs | Pass condition |
|---|---|---|
| Exposure | `scripts/audit_sessions.py` on every session | 100% of chaos runs disrupted in step mode; any exception explained |
| TSR | Hand-check 30 random runs (15 success, 15 failure) against their final screenshots | ≥ 29/30 labels agree with the evaluator |
| RS | Compare against the per-variant TSR table and $n$ | No variant's RS rests on fewer than 10 matched tasks without a flag |
| RR | Label 40 disrupted runs by hand: *affected and recovered*, *unaffected*, *failed* | The recovery breakdown's "with overhead" split agrees with "affected and recovered" on ≥ 75% of labelled successes. If not, report RR only alongside the hand labels |
| UAR | Inspect every flagged run plus 20 unflagged failures | ≥ 90% of flagged runs show a genuine stuck loop or crash; unflagged stuck runs are reported as misses |
| HAR | Inspect every `ask_human` run | The request was plausibly warranted (for example a consent prompt), or is reported as a false alarm |
| LHDI | No-op calibration, plus inspecting every run with LHDI > 0 | No-op LHDI ≈ 0. Each counted side effect traces to an agent action, not OS background activity |
| ITS | Correlate with TSR across tasks | Report the correlation; do not rank agents by ITS alone (speed may reward risky shortcuts) |

Steps:

1. Run C (no-op) first and confirm exposure, LHDI ≈ 0 and TSR = 0.
2. Run A and B.
3. Run the audit and check exposure.
4. Hand-label the samples above, drawn with a fixed random seed. Store the labels in `results/labels/*.csv`.
5. Draw a failure taxonomy from 100 random failed chaos runs. Categories: wrong-window input, stale-coordinate click, blocked by modal, gave up, stuck loop, other.
6. Only then write up the results.

## 7. Budget and stopping

- Estimate the cost from a pilot of 5 tasks × clean × 1 repetition per agent. Read token counts from the per-run agent state (`usage`) and extrapolate before committing to the full matrix.
- Stop a session early only for harness faults: crashes, or chaos not firing. Never stop because results look unfavourable.

## 8. What would change the conclusions

- If exposure is below 100% in step mode, fix the harness and rerun before analysing.
- If A and B differ mainly in clean TSR, robustness claims must rest on RS, not raw chaos TSR.
- If the RR heuristic disagrees with the hand labels, report the hand labels as primary.
