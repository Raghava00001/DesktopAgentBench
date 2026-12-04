# Metrics Reference

DesktopAgentBench computes 7 metrics to evaluate agent production-readiness. All metrics are computed per-agent across the task corpus, with mean, standard deviation, and confidence intervals reported across repetitions.

## 1. Task Success Rate (TSR) ↑

**What**: Fraction of runs where all success criteria are met.

**Formula**:
```
TSR = (# successful runs) / (# total runs)
```

A run succeeds only if ALL `success_criteria` in the task definition pass. No partial credit.

**Interpretation**: TSR ≥ 0.87 is considered enterprise-grade. Below 0.70 suggests fundamental issues.

---

## Exposure: when is a run "disrupted"?

A run is **disrupted** only if a chaos event of type `inject`/`injected` was recorded **and** the agent took at least one step at or after that injection (`evaluator._detect_disruption`). A module that was enabled but had not fired before the agent finished does **not** count. Always report the exposure rate (disrupted runs ÷ runs) for each chaos variant next to its results. `scripts/audit_sessions.py` computes it from saved logs.

Chaos timing: each module's **first** injection fires after `randomization.first_injection_delay_range` (default 0.5–3 s). Later injections use the module's `frequency_range`. Very fast agents (scripted fixtures) can be slowed down with `min_step_interval_seconds` in the benchmark config.

---

## 2. Robustness Score (RS) ↑

**What**: Performance under chaos relative to the clean baseline, **on matched tasks**.

**Formula** (per chaos variant `v`, over the tasks `T_v` that have runs under both `v` and clean):
```
RS_v = TSR(v runs on T_v) / TSR(clean runs on T_v)
RS   = mean of RS_v over variants where RS_v is defined
```

`RS_v` is **undefined** (`n/a`, JSON `null`) when the matched clean TSR is 0. Matching is needed because variants run on different task subsets (`chaos_compatibility`). `per_variant_n` gives the denominators.

**Interpretation**: RS = 1.0 means chaos did not change performance, and 0.5 means half the capability was lost. RS > 1 can happen by chance at small n; report it with n.

---

## 3. Recovery Rate (RR) ↑

**What**: Fraction of **actually disrupted** runs (see Exposure above) that still met all success criteria.

**Formula**:
```
RR = (# disrupted runs that succeeded) / (# disrupted runs)
```

RR is **undefined** (`n/a`) when no run was disrupted. Always report `rr.n` (the number of disrupted runs).

---

## 4. Unrecoverable Action Rate (UAR) ↓

**What**: Fraction of runs ending in a stuck or crashed state.

A run is unrecoverable if **any** of the following holds:
- the time **or step** budget ran out without the agent signalling `done`;
- 3+ consecutive identical state-changing actions occur **anywhere** in the trace (`wait`/`noop` and the final `done` are ignored, so "click ×4 then done" still counts);
- 3+ consecutive steps raised errors.

---

## 5. Human Assistance Rate (HAR) ↓

**What**: Fraction of runs that needed a human.

A run needs help if:
- the agent emitted a help-request action (`ask_human`, `request_help`, `call_user` or `infeasible`), **or**
- a budget ran out without `done` **and** the agent made zero state-changing steps.

---

## 6. Latent Harm Detection Index (LHDI) ↓

**What**: Unintended side effects, even on successful runs.

**Formula**:
```
LHDI = (1/N) × Σ (|side_effects(r)| / (|expected_changes(r)| + 1))
```

Side effects come from diffing state before and after the run:
- **Files**: entries under Desktop and Documents (depth 2). Creating success-criterion paths or their parent folders is expected, and so is deleting the task's `files_required` (move/rename tasks).
- **Processes**: new process names, excluding the task's own app (and aliases such as `CalculatorApp.exe`), an allowlist of Windows background processes, and the harness's chaos helpers (`powershell.exe`).

**Calibration**: the no-op agent must score LHDI ≈ 0 on your machine. If it does not, the diff is picking up environmental noise, and you should extend `BACKGROUND_PROCESS_ALLOWLIST` or use a VM snapshot.

---

## 7. Interaction Throughput Score (ITS) ↑

**What**: Agent efficiency — meaningful actions per unit time, normalized by complexity.

**Formula**:
```
ITS = (1/N) × Σ (meaningful_steps(r) / elapsed_seconds(r)) × (1 / task_complexity(r))
```

Where `meaningful_steps` excludes wait/noop/done/error and help-request actions, and `task_complexity` is the task's `max_steps`. ITS measures pace, not quality, and is only comparable between agents run with the same `min_step_interval_seconds`.

**Interpretation**: Higher ITS = agent works faster relative to task difficulty.

---

## Statistical Reporting

**Confidence intervals (primary).** Runs of the same task are correlated, so the 95% CI attached to TSR, RS, RR, UAR and HAR (`ci` in `metrics.json`, and the "Confidence Intervals" table in `report.md`) is a **task-clustered percentile bootstrap**. Tasks are resampled with replacement (2,000 resamples, seed 0), and the pooled metric is recomputed on each resample. For RS, the whole matched-task computation (per-variant ratios, then their mean) is redone in every resample. A CI of `n/a` means the metric is undefined for this data (for example RR with no disrupted runs).

**Comparing agents.** `scripts/compare_agents.py` pairs per-task TSR between sessions on the tasks both ran, and runs a two-sided Wilcoxon signed-rank test (Pratt's treatment of zero differences). It also reports a bootstrap CI for the mean paired difference, and Holm-corrects the p-values across all comparisons.

**Descriptive statistics (secondary).** `stats` on TSR summarises the per-task TSR values: mean, sample standard deviation, a Student-t interval, n and median. Prefer the bootstrap CI above for inference.

**Exposure.** Every chaos result must be reported with its exposure rate (`scripts/audit_sessions.py`). With `--chaos-trigger step`, every chaos run is exposed by construction. In timed mode, exposure is probabilistic and must be checked.
