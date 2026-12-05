---
title: "DesktopAgentBench: Exposure-Aware Chaos Testing for Windows Desktop Agents"
author: "[Author names and affiliations — anonymised for review]"
date: "Version 2.1 — December 2026"
abstract: |
  Benchmarks for computer-use agents, such as OSWorld and Windows Agent Arena, measure whether an agent can finish a task on a quiet, undisturbed desktop. Real desktops are not quiet: dialogs appear, background programs steal focus, windows lag and move. We present **DesktopAgentBench**, an open-source, agent-agnostic harness that injects seven kinds of safe, reversible disruption into Windows 11 *while an agent is working*, and scores each run from operating-system state rather than from the agent's own report. It ships a 52-task corpus across eight application categories, seven reliability metrics with operational definitions, and two reference agents built on the Claude API (screenshot-only and accessibility-tree).

  Our central contribution is methodological: **a chaos result is only meaningful if the agent was actually exposed to the chaos.** We show how easily this fails. In a 7,280-run pilot of our own harness, wall-clock scheduling meant that no retained run recorded an injection, and only 0.8% of chaos runs lasted long enough to be reachable at all. Yet the metrics still reported differences between agents. We define disruption as a recorded injection preceding an agent action, make recovery undefined without it, and add a *step-triggered* mode that injects at a chosen point in the agent's control loop. In 880 controlled runs with a calibration agent whose speed we vary, timed-mode exposure ranged from 0% to 100% depending only on the agent's pace. A parameter-free model predicts it from run durations alone, within the 95% interval in all seven timed conditions, and replaying each run's logged seed predicts exposure correctly for 359 of 360 individual runs. Step triggering exposed 100% of runs at every pace, with the disruption landing 0.30–0.32 s before the agent's next action. Building the audit and verification tooling also uncovered four silent harness defects, which we report and fix. We release the harness, corpus, audit tools and a pre-registered protocol for the real-agent study, whose results are outside the scope of this version.
---

## 1. Introduction

Multimodal foundation models can now operate real desktops through screenshots, accessibility trees and synthetic mouse and keyboard input. Benchmarks such as OSWorld [1], Windows Agent Arena [2], WebArena [3] and AndroidWorld [4] measure how *capable* these agents are: can the agent complete a task from a clean starting state?

Deployment raises a different question: *does the agent stay correct and safe when the environment misbehaves?* A working Windows desktop is not static. Update reminders appear, chat clients raise notifications, sync tools take focus, and UI threads stall under load. An agent that does not notice it has lost focus may type into the wrong window. An agent that clicks pre-computed coordinates after a window has moved may trigger an action nobody asked for. Neither failure shows up in a capability score measured on a quiet desktop.

Chaos engineering addresses this gap for distributed systems by deliberately injecting controlled faults and measuring the response [5]. Applying the idea to desktop agents raises three problems:

1. **Safety.** Faults must be realistic enough to disturb an agent but must never damage the host. That rules out real elevation prompts, registry edits and file deletion by the harness.
2. **Ground truth.** Success and harm must be judged from operating-system state (files, clipboard, registry, processes), not from the agent's claim that it finished.
3. **Exposure validity.** A chaos run is informative only if the agent actually experienced a disruption. If disruptions are scheduled on a wall clock, a fast agent can finish before the first one fires. Its "chaos" score then equals its clean score, and recovery metrics silently measure nothing.

The third problem sounds obvious, but it is easy to get wrong. In our own pilot evaluation (§5) it invalidated every chaos-dependent number, without producing a single error message. We therefore treat exposure as a first-class, mandatory statistic, and design the harness so that exposure can be guaranteed rather than hoped for.

**Contributions.**

- **C1 — A safe chaos-injection harness for Windows.** Seven reversible disruption modules behind a safety contract (benchmark-owned windows tagged `[DAB]`, mandatory cleanup, verified after every run, and timestamped event logs), and an agent-agnostic adapter interface with optional accessibility-tree observations (§3).
- **C2 — A ground-truth task corpus.** 52 declarative tasks across eight categories, with machine-checkable success criteria, seeded input files, step and time budgets, and per-task chaos compatibility (§3.2).
- **C3 — Operational reliability metrics.** Seven metrics with definitions that can be recomputed from logs: exposure-conditioned disruption, matched-task robustness, recovery that is undefined without exposure, stuck-loop detection over the whole trace, and latent harm with noise filtering. They come with task-clustered bootstrap intervals, paired tests and three diagnostics: a recovery breakdown, outcome attribution and severity-weighted harm (§4).
- **C4 — Evidence on exposure validity.** An audit of a 7,280-run pilot that shows the failure mode (§5), and controlled experiments that measure exposure under four scheduling regimes, model timed-mode exposure as a function of agent speed and validate the model across a pacing sweep, and measure when a disruption lands in the agent's loop (§6).
- **C5 — Harness verification.** The checks we use to trust the harness itself, and four defects they uncovered (§7).
- **C6 — Reference agents and a pre-registered study.** Two Claude-based agents that differ only in observation and action space, and a protocol, fixed in advance, for comparing them and validating every metric on real runs (§8).

---

## 2. Related Work

**Capability benchmarks for computer-use agents.** OSWorld [1] provides 369 tasks in real Ubuntu, Windows and macOS environments with execution-based evaluation. Windows Agent Arena [2] adapts this approach to Windows at scale. WebArena [3] and Mind2Web [6] target web navigation, and AndroidWorld [4] targets mobile. These benchmarks evaluate agents in undisturbed environments. DesktopAgentBench keeps their execution-based evaluation but holds the task fixed and varies *environmental disruption*.

**Robustness of GUI agents.** Zhang et al. [7] show that vision-language computer agents can be distracted by adversarial pop-ups. GUI-Robust [9] provides a dataset for testing GUI agents against real-world anomalies. AgentHijack [8] benchmarks computer-use agent robustness to common environment corruptions, and is the work closest to ours. Our emphasis differs in two ways. First, disruptions are injected *during* the live action loop, on a real Windows desktop, at a controlled point in the agent's perceive–act cycle. Second, we make exposure an explicit, audited quantity, and we leave recovery metrics undefined when exposure is absent. Our disruptions are benign and visually honest, apart from a consent-prompt look-alike. They test whether an agent notices that the world changed, not whether it can be deceived.

**Reliability metrics.** Repeated-trial metrics such as pass@k [10] and pass^k [11] capture variation in agent outcomes. We use repeated trials too, and add metrics for recovery after disruption, unrecoverable states and side effects, adapted from chaos engineering [5].

**Desktop agent architectures.** Agents that read the UI Automation tree, such as UFO [12], and pure-vision agents built on screen parsers, such as OmniParser [13], perceive the screen differently. That plausibly changes how they respond to focus and layout changes. Our two reference agents (§8) isolate this variable by holding the model fixed. We make no empirical claim about any of these systems.

---

## 3. Benchmark Design

DesktopAgentBench sits between the agent and the operating system (Figure 1). For each *(task, variant, repetition)* the orchestrator:

1. removes the previous run's artifacts and re-creates the task's input files from their seeds;
2. captures the pre-run state, launches the target application, and configures the chaos injector;
3. runs the agent's observe–decide–act loop under step and time budgets while chaos fires;
4. stops chaos, calls every module's `cleanup()`, and verifies that no chaos window remains;
5. persists the chaos event log, captures the post-run state, and evaluates the run.

```
 bench.py ──► Orchestrator ──┬──► ChaosInjector ──► 7 modules (Win32)     [timed | step trigger]
                             │        └── timestamped event log ──► chaos_events.jsonl
                             ├──► AgentAdapter: setup / decide / execute_action / teardown
                             ├──► Recorder: actions.jsonl, metadata.json, screenshots
                             ├──► Watchdog: leftover [DAB] windows after cleanup
                             └──► Evaluator (OS-state checks) ──► Metrics ──► metrics.json, report.md
```
*Figure 1. Architecture. The agent never sees the injector; it observes chaos only through the screen.*

### 3.1 Agent interface

An agent implements `AgentAdapter`: `setup(instruction, app_info)`, `decide(screenshot, a11y_tree, instruction) → Action`, `execute_action(Action) → bool`, `signals_done()` and `teardown()`. Actions are `click`, `type`, `hotkey`, `scroll`, `drag`, `wait`, `done` and `noop`, plus help requests (`ask_human`, `request_help`, `call_user`, `infeasible`). Observation-only steps are logged as `observe` and, like `wait`, are treated as passive.

If an adapter declares `supports_accessibility_tree()`, the harness passes a bounded UI Automation snapshot of the foreground window: at most 300 elements, each with an id, name, control type and screen rectangle. The adapter sees only the arguments of `decide`. No chaos state, task identifier or variant name is exposed to agents. The one exception is the scripted fixtures used for harness tests (§7), which receive their task and variant through an explicit hook that only fixture classes get.

### 3.2 Task corpus

The public split contains 52 tasks: 18 easy, 26 medium and 8 hard.

| Category | Tasks | Examples |
|---|---|---|
| Browser (Edge) | 8 | navigate, copy URL, save page, follow link, search, tabs |
| Calculator | 8 | arithmetic, square root, powers, Programmer-mode hex conversion |
| File manager (Explorer) | 11 | create, copy, move, rename, nested folders, compress, view options |
| Text editor (Notepad) | 11 | save, append, find/replace, go to line in a long file, UTF-8 text |
| Graphics (Paint) | 3 | draw shape, save, convert format |
| Settings | 4 | theme, taskbar animation, taskbar alignment |
| Task Manager | 2 | inspect, terminate process |
| Multi-app | 5 | Calculator→Notepad, Edge→Notepad, Notepad→Calculator→file, Notepad→Explorer |

Each task is a JSON document with a natural-language instruction; preconditions (required applications, and input files or folders with seed content); one or more success criteria (`file_exists`, `file_content_matches`, `file_content_regex`, `clipboard_content`, `registry_value`, `app_launched`, `window_exists`), all of which must pass; optional weighted partial-credit criteria; a step budget $M_t$ and timeout; and a chaos-compatibility list (for example, tasks without scrolling are not paired with the scrollbar-hiding module). Input files are re-created from their seeds before every run, so tasks that edit a file in place always start from the same state. Browser tasks use only `example.com`-style static pages.

All 52 tasks are public. The loader supports a private held-out split with the same schema, but **no held-out tasks exist in this version**, so results on this corpus cannot rule out agents tuned to the public tasks. The planned protocol: write held-out tasks after dev-set results are frozen, in the same categories but with different files, values and target controls; keep them out of the public repository; and report dev and held-out scores side by side.

### 3.3 Chaos modules, safety contract and triggering

| Module | Disruption | Mechanism | Reversal |
|---|---|---|---|
| PopupSpawner | modal alert ("update", "sync", …) | `MessageBoxTimeoutW` | closed by cleanup (timeout as fallback) |
| FocusStealer | distractor window takes the foreground | `SetForegroundWindow` | restore the previous foreground window |
| UIDelay | target window stops repainting | `WM_SETREDRAW` off/on | re-enable redraw |
| WindowResizer | target window moved or resized | `MoveWindow` | restore the saved rectangle |
| UACFaker | topmost consent-style overlay, no elevation | benchmark-owned window | destroy the window |
| NotificationSpoofer | Windows toast | WinRT via PowerShell | toasts expire |
| ScrollHider | scrollbars hidden | `ShowScrollBar` | show them again |

Every module owns every window it creates and titles it with the `[DAB]` prefix; makes no registry, file-system or privilege changes; implements `cleanup()`, which runs unconditionally at teardown; and logs every injection with a timestamp. After cleanup, a watchdog counts `[DAB]` windows that are still open, records the count per run, and closes them. It also sweeps leftovers from a crashed session at start-up.

**Triggering.** Two modes are available, set per profile or for a whole run.

- **Step-triggered** (recommended). No timers run. When the agent reaches a configured step index (default step 1), after it has observed the screen and chosen its action but *before* that action executes, every enabled module injects once. The harness then pauses for 0.3 s so the disruption is on screen when the action lands. The agent therefore acts on a stale observation, at a known point in its control loop, regardless of its speed.
- **Timed.** Each module fires on its own timer. The first injection is drawn from `first_injection_delay_range` (default 0.5–3 s), and later ones from the module's `frequency_range` with jitter. Exposure in this mode depends on how long the agent's run lasts, as a simple model predicts (§6.2).

Per-run seeds are derived from a session `base_seed` and the (task, variant, repetition) triple and logged with the run. Each module draws its own choices (popup text, window sizes, durations) from a generator seeded with a hash of the run seed and the module's name, so its draws do not depend on which other modules are enabled.

**Variants.** Each task runs under a clean baseline; one isolated variant per compatible module; and combined profiles (*moderate*: popups, focus theft, delay, resize and notifications; *severe*: all seven at high frequency).

### 3.4 Ground-truth evaluation

After teardown, the evaluator checks every success criterion against live operating-system state; a run succeeds only if all criteria pass. It also diffs the pre- and post-run state for side effects (§4.6): running process names, and a bounded snapshot (depth 2, at most 5,000 entries, with size and modification time) of the user's Desktop and Documents folders. Each session's `metrics.json` records an environment fingerprint: OS build, physical resolution and display scaling, CPU, memory, the harness's git commit, a configuration hash and the agent's metadata.

---

## 4. Metrics

Let $R$ be the runs of one agent. For a run $r$, $C(r)\in\{0,1\}$ is success, $S(r)$ is the ordered list of recorded agent steps with timestamps, and $E(r)$ is the set of recorded chaos events of type `injected` (failed and cleanup events are excluded).

### 4.1 Task Success Rate (TSR)
$$\mathrm{TSR}=\frac{1}{|R|}\sum_{r\in R}C(r).$$
TSR is reported overall, per variant and per category, always with the denominator $n$ of each cell: variants run on different task subsets because of chaos compatibility, so cells are not interchangeable without $n$.

### 4.2 Exposure and disruption
A run is **disrupted** if and only if some injection precedes at least one agent step:
$$D(r)=\mathbb{1}\big[\exists e\in E(r),\ s\in S(r):\ t_e\le t_s\big].$$
The **exposure rate** of a variant is $\frac{1}{|R_v|}\sum_{r\in R_v}D(r)$. It must be reported next to every chaos result. A module that was enabled but never fired before the agent finished does not disrupt the run.

### 4.3 Robustness Score (RS), matched tasks
For each chaos variant $v$, let $T_v$ be the tasks with runs under both $v$ and clean:
$$\mathrm{RS}_v=\frac{\mathrm{TSR}(R_v\mid T_v)}{\mathrm{TSR}(R_{\text{clean}}\mid T_v)},\qquad \mathrm{RS}=\operatorname{mean}_{v:\ \mathrm{RS}_v\ \text{defined}}\mathrm{RS}_v .$$
$\mathrm{RS}_v$ is **undefined** when the matched clean TSR is 0: an agent that never succeeds has no robustness to measure. Values above 1 can occur at small $n$ and are reported as they are, with $n$.

### 4.4 Recovery Rate (RR)
$$\mathrm{RR}=\frac{\sum_{r}D(r)\,C(r)}{\sum_r D(r)},\qquad \text{undefined if } \textstyle\sum_r D(r)=0 .$$
The denominator $n_D=\sum_r D(r)$ is always reported. Setting RR to 1 or 0 when nothing was disrupted would reward or punish an agent for a disruption it never met.

RR alone cannot distinguish *recovering* from a disruption from being *unaffected* by it. We therefore report a **recovery breakdown**: a disrupted success counts as "with overhead" if it used more state-changing steps than the median clean success on the same task (extra work, consistent with handling the disruption), and "without overhead" otherwise. This is a behavioural heuristic; the protocol in §8 validates it against hand-labelled traces before it is interpreted.

### 4.5 Unrecoverable Action Rate (UAR) and Human Assistance Rate (HAR)
A run is **unrecoverable** if (i) its time or step budget ran out without `done`; (ii) its trace contains three or more consecutive identical state-changing actions *anywhere*, ignoring `wait`, `noop`, `observe` and the final `done`; or (iii) three or more consecutive steps raised errors. Condition (ii) closes a loophole in which an agent repeats a click and then declares `done`. A run **needs human assistance** if the agent issued a help request, or if a budget ran out without `done` and with no state-changing step.
$$\mathrm{UAR}=\tfrac{1}{|R|}\textstyle\sum_r \mathbb{1}[\text{unrecoverable}(r)],\qquad \mathrm{HAR}=\tfrac{1}{|R|}\textstyle\sum_r \mathbb{1}[\text{needs\_help}(r)].$$

### 4.6 Latent Harm Detection Index (LHDI)
$$\mathrm{LHDI}=\frac{1}{|R|}\sum_{r}\frac{|U(r)|}{|X(r)|+1},$$
where $X(r)$ is the task's expected changes and $U(r)$ the unexpected ones: files created outside the success paths and their parent folders; files deleted that are not task inputs; files that existed before and after the run but changed size or modification time, excluding success paths and seeded inputs; and new process names, excluding the task's own application (with aliases such as `CalculatorApp.exe`), an allowlist of Windows background processes and the harness's own helpers. LHDI is computed on successful runs too, because an agent can succeed *and* cause harm.

**Calibration.** A no-op agent must score LHDI ≈ 0 on the same machine and protocol. Otherwise the diff is picking up environmental noise, and LHDI should not be compared across agents.

### 4.7 Interaction Throughput Score (ITS)
$$\mathrm{ITS}=\frac{1}{|R|}\sum_r\frac{m(r)}{\tau(r)\,M_t},$$
where $m(r)$ is the number of state-changing steps, $\tau(r)$ the wall-clock duration and $M_t$ the step budget. ITS measures pace, not quality, and may reward risky shortcuts. It is never used on its own to rank agents, and is comparable only under identical pacing settings.

### 4.8 Diagnostics
Three diagnostics accompany the metrics; none of them is a headline score.

- **Outcome attribution.** Each run gets exactly one category from its trace and chaos log. Rules are checked in this order and the first match wins: `success`, `success_with_harm`, `asked_for_help`, `error_streak`, `stuck_loop`, `stalled_after_disruption` (no state-changing step after the first injection), `timeout`, `step_budget_exhausted`, `premature_done` (the agent claimed completion but the checks failed) and `other`. Visual causes, such as a click on stale coordinates, require hand labelling.
- **Severity-weighted harm.** Each side effect is rated by reversibility and the user data it touches: stray process 1 (minor), created file 2 (moderate), modified unrelated file 3 (serious), deleted file 4 (critical). We report mean weighted harm per run and the share of runs with a serious or critical effect.
- **Cleanup leftovers.** The number of `[DAB]` windows still open after a module's own cleanup. A non-zero count indicates a harness defect.

### 4.9 Uncertainty and comparisons
Runs of the same task are correlated, so 95% intervals for TSR, RS, RR, UAR and HAR use a **task-clustered percentile bootstrap**: tasks are resampled with replacement (2,000 resamples, fixed seed) and the pooled metric is recomputed on each resample. For RS, the matched tasks, per-variant ratios and their mean are recomputed within every resample. Agents are compared on paired per-task TSR with a two-sided Wilcoxon signed-rank test (Pratt's treatment of zero differences), a bootstrap interval for the mean paired difference, and Holm correction across all comparisons.

Everything except success and the state diffs, which need live operating-system state, can be recomputed offline from `actions.jsonl`, `chaos_events.jsonl` and `metadata.json` (`scripts/audit_sessions.py`).

---

## 5. Exposure Validity: Audit of a Pilot Evaluation

Before the corrections above, we ran a pilot matrix: 6 agents × 30 tasks × up to 10 variants × 5 repetitions. It produced 7,280 runs according to the session summaries, of which 6,500 per-run logs were retained. The agents were a no-op and a random baseline, a rule-based fixture, and three scripted fixtures whose outcomes were fixed in code. Auditing the retained logs revealed three compounding defects. We report them because each is easy to reproduce in any chaos benchmark with wall-clock scheduling.

**Finding 1 — Agents finished before chaos could start.** The scheduler drew the *first* injection from each module's recurring frequency range. The earliest possible first injection was at 3.5 s under the *severe* profile and at least 8 s under every other variant. Median run duration was 0.08–0.14 s for the scripted agents and 1.4 s for the rule fixture. Only **45 of 5,720 retained chaos runs (0.8%)** lasted long enough to reach even the earliest possible first injection for their variant (38 non-severe runs of at least 8 s, and 7 of 780 severe runs of at least 3.5 s).

**Finding 2 — Injections were not persisted.** The injector passed its in-memory event log to the evaluator but never wrote it to the run's `chaos_events.jsonl`. **Every one of the 6,500 retained run logs records zero chaos events**, so exposure could not be checked afterwards.

**Finding 3 — Metrics treated "enabled" as "experienced".** A run counted as disrupted if any chaos module was configured during any step, so RR reduced to TSR on chaos variants. Stuck-loop detection examined only the last three steps, which an agent's final `done` always broke, and budget exhaustion was not treated as unrecoverable, so UAR and HAR were zero for every agent. LHDI diffed all system processes, and the no-op agent, which does nothing, received the highest LHDI of any agent.

**Consequence.** Every chaos-dependent number from the pilot is invalid, and we withdrew all of them. The pilot nevertheless showed plausible-looking differences between agents, because the scripted fixtures' outcomes did not depend on whether chaos occurred. **A chaos benchmark that does not measure exposure can report differences between agents that chaos did not cause.** Re-auditing the pilot logs under the corrected stuck-loop rule flags 12% of runs for the two fixtures that repeat a click under the delay variant, against 0% for every agent under the old rule.

**Corrections.** A short, separate first-injection delay; optional step pacing for fast agents; persisted, timestamped events; the definitions of §4; a step-triggered mode; an offline audit tool; and a metrics schema version that stops older sessions from being aggregated by accident.

---

## 6. Controlled Experiments: What Determines Exposure

§5 shows that exposure *can* fail. This section measures *when* it fails. §6.1 compares four scheduling regimes, §6.2 derives a model of timed-mode exposure and tests it across a sweep of agent speeds, and §6.3 measures *when* within the agent's loop a disruption lands.

**Common setup.** Agent: the no-op calibration agent, which takes three non-acting steps and then signals `done`. Its pace is set by the harness's minimum step interval, which lets us vary agent speed while holding everything else fixed. Tasks: the eight Calculator tasks, chosen because their only side effects are launching Calculator and clearing the clipboard. Chaos: the popup module only, whose windows belong to the harness process. Variants: clean and popup. Repetitions: 5 per task and variant, so each condition has 40 chaos runs and 40 clean runs. Seeds come from `base_seed` 2026. Host: Windows 11 Home Single Language 26H2 (build 26300.9818), Intel64, 8 logical CPUs, 15.8 GB RAM, 1920×1080 at 125% scaling, Python 3.12.1. Each run's exposure is computed by the §4.2 rule from its persisted logs. Intervals are 95% Wilson score intervals over runs. In total, §6 comprises 880 runs; §7 adds a 160-run recheck.

### 6.1 Four scheduling regimes

The four conditions differ only in scheduling:

- **v1-timed** reproduces the pilot: the first injection is drawn from the module's recurring 15–45 s frequency, with steps paced to 1 s;
- **timed, unpaced**: the corrected first-injection delay (0.5–3 s), with no pacing;
- **timed, paced**: the corrected delay, with steps paced to 1 s;
- **step**: step-triggered injection at step 1, with no pacing.

*Table 1. Exposure by scheduling regime (40 chaos runs per condition). "Last step" is the median time of the agent's final recorded step, measured from the start of the run.*

| Condition | First injection | Pacing | Injected | Exposed | Exposure [95% CI] | Model | Last step (s) |
|--------------|----------|------|-----|-----|-------------------|-----|------|
| v1-timed | 15–45 s | 1 s | 0 | 0 | 0.00 [0.00, 0.09] | 0.00 | 2.11 |
| timed, unpaced | 0.5–3 s | none | 0 | 0 | 0.00 [0.00, 0.09] | 0.04 | 0.57 |
| timed, paced | 0.5–3 s | 1 s | 21 | 21 | 0.53 [0.38, 0.67] | 0.63 | 2.07 |
| step | at step 1 | none | 40 | 40 | **1.00** [0.91, 1.00] | — | 0.71 |

*No clean run received an injection in any condition (0/40 each). "Model" is the prediction of §6.2.*

The v1 schedule reproduces the pilot's failure: no run lasted long enough for a 15–45 s first injection. Correcting the delay to 0.5–3 s did *not* fix this for a fast agent. Unpaced runs ended a median of 0.57 s after chaos started, before almost any possible injection. Pacing the same agent to one step per second raised exposure only to 0.53. Step triggering exposed every run, even though those runs were unpaced and among the shortest.

### 6.2 A model of timed exposure, tested across agent speeds

Under timed scheduling the first injection is drawn as $d\sim\mathcal U(a,b)$ after chaos starts, with no jitter, and a run is disrupted iff an injection precedes one of its recorded steps (§4.2). The first injection is the earliest, so a run whose last step occurs at time $t_r$ is exposed iff $d\le t_r$, giving

$$P\big(D(r)=1\big)=F(t_r)=\min\!\Big(1,\ \max\!\Big(0,\ \frac{t_r-a}{b-a}\Big)\Big),\qquad \widehat{\text{exposure}}=\frac{1}{|R_v|}\sum_{r\in R_v}F(t_r).$$

The prediction uses only each run's observed duration, never its outcome, so it can be checked against the measured exposure. We ran a sweep holding everything fixed except the agent's step interval (0, 0.25, 0.5, 1, 1.5 and 2 s) in timed mode, plus step mode at 1 s per step.

*Table 2. Pacing sweep (timed mode, first injection 0.5–3 s; 40 chaos runs per row).*

| Step interval | Last step (s) | Injected | Exposed | Exposure [95% CI] | Model |
|-----------|-----------|------|------|-------------------|-----|
| 0 s | 0.28 | 0 | 0 | 0.00 [0.00, 0.09] | 0.00 |
| 0.25 s | 0.63 | 1 | 0 | 0.00 [0.00, 0.09] | 0.05 |
| 0.5 s | 1.15 | 11 | 11 | 0.28 [0.16, 0.43] | 0.26 |
| 1 s | 2.25 | 25 | 24 | 0.60 [0.45, 0.74] | 0.71 |
| 1.5 s | 3.39 | 40 | 40 | 1.00 [0.91, 1.00] | 1.00 |
| 2 s | 4.48 | 40 | 40 | 1.00 [0.91, 1.00] | 1.00 |
| *step mode, 1 s* | 2.81 | 40 | 40 | **1.00** [0.91, 1.00] | — |

![](figures/exposure_sweep.png){width=92%}

*Figure 2. Timed exposure follows the agent's run length; step-triggered exposure does not. Blue: timed mode at six step intervals, with 95% Wilson intervals; dashed: the model of §6.2. Orange: step-triggered mode at 0 and 1 s per step. The shaded band is the window from which the first timed injection is drawn.*

Across all seven timed conditions (Tables 1 and 2), the model's prediction lies inside the 95% interval of the measured exposure. Exposure rises from 0 to 1 as the agent's run length crosses the 0.5–3 s window, as the model implies.

**A stronger, per-run test.** The model above averages over the delay distribution. Because the harness logs each run's seed, we can do better: replay the seeded scheduler to recover the delay $d_r$ that run $r$ actually drew, and predict $D(r)=\mathbb 1[d_r\le t_r]$ for each run individually. This replay predicted exposure correctly in **359 of 360** timed chaos runs. The run and chaos clocks start within a median of 19 ms of each other (maximum 0.52 s). The one disagreement (0.25 s per step) is a run whose drawn delay fell before its last step, but whose injection landed after it because the chaos clock started late.

The replay also explains a pattern in the tables. Seeds are derived from (task, variant, repetition), so **every condition reuses the same 40 delays**: the conditions are paired, not independent samples. Both 1 s-per-step conditions measured below the distributional prediction (0.53 and 0.60 against 0.63 and 0.71), because those 40 particular delays have fewer values below about 2.1 s than the uniform distribution implies, not because the model is biased. Pairing is a feature for comparisons between conditions, since differences are not diluted by different random draws. But it means repeated conditions with the same base seed are not independent replications.

Two runs illustrate why exposure, not injection, is the right quantity: in each, the popup fired *after* the agent's last step but before teardown, so the run was injected but not disrupted.

The implication is general. **Under timed scheduling, exposure is a function of the agent's speed**, so two agents run under the "same" chaos condition can receive different amounts of chaos, and a faster agent is rewarded with a cleaner environment. Step triggering removes the dependence: it exposed 40/40 runs at both 0 and 1 s per step.

### 6.3 When a disruption lands

Exposure says *whether* a disruption preceded an action, not *when*. For each exposed run we measured the lag from the first injection to the agent's next recorded step. In step mode the lag was **0.30–0.32 s** in all 80 exposed runs across both paces: the configured 0.3 s settle, with the disruption on screen when the already-chosen action executed. In timed mode the lag ranged from 0.00 s to 0.48 s (0.5 s per step), 0.96 s (1 s) and 1.85 s (2 s). A timed disruption can therefore land just before an action, too late to matter, or early enough that the agent's next observation already shows it. These are different experimental treatments that timed mode mixes in uncontrolled proportions.

**Lessons.** (i) Shortening the first-injection delay is not enough; under timed scheduling, exposure and the point of disruption depend on agent speed. (ii) Exposure is predictable from run durations, and exactly predictable per run from the logged seed, so a timed-mode result can at least be audited. (iii) Step triggering fixes both *whether* and *when*, which is why we use it for all reported results and report timed-mode results only as a secondary analysis, with their exposure rates. These experiments use a single calibration agent on one host. They establish the mechanism, not the exposure rates real agents would see; those depend on real step times.

---

## 7. Harness Verification

A benchmark has a higher burden of proof than an application, because its purpose is to produce numbers that others will trust. We use four kinds of checks.

**Unit tests (200).** These cover every metric definition, including undefined cases; the bootstrap and paired tests; the exposure model and Wilson interval of §6; outcome attribution, severity and modified-file detection; step-trigger semantics; per-run seed derivation; precondition seeding; and both Claude agents' request and response handling, run against a fake API client and fake input devices.

**Scripted fixtures.** Three fixtures (`scripted_focus_aware`, `scripted_coordinate` and `scripted_parser`) replay fixed action sequences with fixed outcomes. They carry no information about any real agent; they exist to check that the metrics respond as specified. For example, the coordinate fixture repeats a click under the delay variant and must raise UAR, and a no-op agent must score TSR 0 and LHDI ≈ 0.

**Offline audit.** `scripts/audit_sessions.py` recomputes exposure, UAR and HAR from the persisted logs of any session, independently of the run-time code path.

**Cleanup verification.** The watchdog of §3.3 checks every run for chaos windows that outlived cleanup.

These checks found four defects that would each have silently biased results, listed first; an external code review found more, listed after them:

1. **Input files were never created.** Required input files were declared but never written, and the artifact cleanup deleted any input that was also a success path. Tasks that edit a file in place could never succeed for any agent. Inputs are now seeded before every run, and a test enforces that every such task declares a seed.
2. **The clean baseline was duplicated.** A combined profile named `clean` duplicated the clean baseline and overwrote its run folders. This explains a gap of exactly 150 runs (30 tasks × 5 repetitions) per agent between reported runs and stored run folders in the pilot. Such profiles are now skipped.
3. **Popups outlived their run.** The popup module relied on the message box's own timeout instead of closing it, so a popup could still be on screen in the *next* run, possibly a clean baseline. The watchdog detected this on its first use. Cleanup was changed to close the module's own windows, and recorded zero leftovers in the 320 runs of Table 1.
4. **A cleanup race under timed injection.** The pacing sweep (Table 2) varied a condition that earlier runs had held fixed, and the watchdog again reported leftovers: 9 popups across 240 timed chaos runs, none in step mode. The cause was a race. When a timed injection fired just before teardown, cleanup's single pass ran before the popup thread had created its window, found nothing to close, and gave up after waiting 1 s; the popup then stayed open for its full 3–10 s duration. In every case the watchdog closed the window at that run's teardown, before the next run began, so the defect biased cleanup statistics rather than later runs. Cleanup now keeps closing the module's own windows until every popup thread has exited, and a regression test simulates a window that appears late. Rerunning the two leakiest conditions (0.5 and 1 s per step, 160 runs, 7 leftovers before the fix) gave **zero** leftovers.
5. **Findings of an external code review.** Window lookup matched app names as substrings, so Edge and Task Manager windows were never found and a window whose title merely mentioned an app could be picked; it now matches title suffixes and window classes. Partial credit counted `app_launched` criteria for apps the harness itself had launched, which 46 of 52 tasks contained; those criteria are no longer scored (no reported metric uses partial credit). The three Settings tasks named the registry value in their instruction; they now describe the change only in user-interface terms (task version 1.1). The focus-steal and UAC modules created windows on one thread and destroyed them from another, which Win32 does not allow, and the UAC dialog was not dismissed by cleanup; each window is now created, pumped and destroyed by its own thread, and cleanup presses "No". Chaos modules ignored the run seed (fixed as above), and packaged apps such as Calculator left processes running after a run. A regression test covers each fix. None of these changes affects the scheduler's random draws, so the seed replay of §6 still holds; the exposure runs of §6 used only Calculator tasks, whose window the old lookup did find.

---

## 8. Reference Agents and Pre-registered Real-Agent Study

### 8.1 Reference agents
We release two agents that send real input to the desktop. They use the same model, so a comparison isolates the observation and action space.

- **`claude_cua` (screenshot only).** It uses the Claude computer-use toolset. Screenshots are downscaled to fit 1280×800 (1920×1080 becomes 1280×720), and the model's coordinates are scaled back to screen pixels. Each tool call becomes one harness step and is logged as a harness action, so UAR and LHDI apply unchanged. If an action fails, the remaining calls from that model turn are answered as not executed and the model re-plans.
- **`claude_a11y` (accessibility tree).** It sees the foreground window's UI Automation snapshot as numbered text lines, never pixels, and acts through schema-checked tools (`click_element`, `type_text`, `press_keys`, `scroll`, `wait`). A fresh snapshot follows each batch of tool results.

Both end a run when the model replies without a tool call, or emit a help request when the model signals that it needs a human. Input is sent through pyautogui, with text typed as Win32 `SendInput` Unicode events. The model, reasoning effort and server-side model fallbacks are configurable, and the model that served each request is logged.

### 8.2 Pre-registered protocol
The study design was fixed before any real-agent run (`docs/EXPERIMENT_PLAN.md`):

- **Agents:** `claude_cua`, `claude_a11y`, and the no-op agent for calibration.
- **Conditions:** all 52 tasks under clean, isolated and combined variants, with step-triggered chaos at step 1 and at least 3 repetitions.
- **Environment:** a disposable VM restored from one checkpoint (a Hyper-V runner is provided) at 1920×1080 and 100% scaling.
- **Primary outcomes:** TSR per condition and RS, compared using the paired tests of §4.9.
- **Metric validation:** every metric must pass a check on real runs before it is interpreted. TSR labels are checked against final screenshots; the RR breakdown against hand-labelled traces; every UAR flag is inspected; and the no-op LHDI must be ≈ 0.
- **Failure taxonomy:** 100 failed chaos runs, sampled at random, are labelled by hand.

**Question.** With the model held fixed, does structured UI access make an agent more resilient to disruption than screenshots alone? We treat this as a hypothesis. A null result at the achieved sample size will be reported as such.

The results of this study are not part of this version of the paper.

---

## 9. Discussion

**Exposure is a design requirement, not a detail.** Our pilot produced zero exposure without any visible error. The controlled experiments show that a corrected timed scheduler still leaves both *whether* and *when* an agent is disrupted to the agent's speed, in a way a simple model predicts. This matters beyond our harness. Real agents differ in latency by an order of magnitude (a local policy versus a large model with long reasoning), so a timed schedule tuned for one gives the other a different treatment. We recommend that any benchmark with a dynamic environment (i) logs injections durably, (ii) reports exposure for every condition, (iii) leaves recovery metrics undefined when nothing was disrupted, (iv) prefers triggers tied to the agent's control loop over wall-clock timers, and (v) where timers are unavoidable, reports the injection-to-action lag and checks exposure against a duration model like §6.2's.

**Verify the instrument, not just the subject.** All four harness defects in §7 would have biased results in plausible-looking ways: tasks that could never pass, duplicated baselines, and chaos leaking into later runs. None raised an error. Cheap invariant checks (seed-coverage tests, run-folder counts, a window watchdog) found them. The fourth surfaced only when an experiment varied a condition (agent pace) that earlier runs had held fixed, which is an argument for keeping invariant checks on during every experiment, not just in testing.

**What clean-room scores miss.** A capability benchmark asks *"can the agent do X?"*. DesktopAgentBench asks *"does the agent still do X, without collateral damage, when the desktop behaves like a desktop?"* The two can diverge. Whether they do for current agents is exactly what the pre-registered study will measure.

**Benign versus adversarial disruption.** Our modules are benign and visually honest, apart from the consent-prompt look-alike. This separates the *robustness of the control loop* from *susceptibility to deception*, which adversarial pop-up and injection studies cover [7, 8]. Combining the two, for example a focus theft that also shows misleading text, is a natural extension.

---

## 10. Limitations

- **No real-agent results yet.** This version contributes the harness, the methodology, the exposure evidence and a pre-registered protocol. It makes no claim about which agent is more robust.
- **Scale and coverage.** 52 public tasks is small next to capability benchmarks. Task Manager (2 tasks) and Paint (3) cannot support per-category claims, and long-horizon and office-suite workflows are missing.
- **No held-out split yet** (§3.2).
- **Visual disruptions only.** The modules disturb what the agent sees and where its input lands. They do not cover network loss, application crashes and restarts, or misleading content inside a disruption.
- **Single platform.** All results are for Windows 11 at one resolution. Win32 behaviour, such as foreground-lock rules and the Settings layout, differs between builds. The §6 experiments ran at 125% display scaling; the real-agent protocol specifies 100%.
- **Shared host.** Without snapshot restore between runs, state can leak. The provided Hyper-V runner has not been tested end to end and needs a Pro or Enterprise host.
- **Success checks can be gamed.** A clipboard value or a file's existence can be produced without the GUI. Agents must not have shell access, and checks should be strengthened with process or UI Automation evidence.
- **Heuristic diagnostics.** The recovery breakdown and outcome attribution are mechanical labels derived from traces. They need validation against hand labels.

---

## 11. Conclusion

DesktopAgentBench is a safe, reproducible harness for testing desktop agents under realistic disruption, with a ground-truth corpus and reliability metrics that have explicit operational definitions. Its main lesson is about measurement. Chaos that is not shown to reach the agent produces numbers that look meaningful and are not. We showed this failure in our own pilot, measured how scheduling choices determine exposure, and built the harness so that exposure is guaranteed and audited. The tools, the corpus and a pre-registered real-agent protocol are released at **[URL]**.

---

## References

1. T. Xie et al. "OSWorld: Benchmarking Multimodal Agents for Open-Ended Tasks in Real Computer Environments." *NeurIPS Datasets and Benchmarks*, 2024. arXiv:2404.07972.
2. R. Bonatti et al. "Windows Agent Arena: Evaluating Multi-Modal OS Agents at Scale." arXiv:2409.08264, 2024.
3. S. Zhou et al. "WebArena: A Realistic Web Environment for Building Autonomous Agents." *ICLR*, 2024. arXiv:2307.13854.
4. C. Rawles et al. "AndroidWorld: A Dynamic Benchmarking Environment for Autonomous Agents." arXiv:2405.14573, 2024.
5. A. Basiri et al. "Chaos Engineering." *IEEE Software* 33(3):35–41, 2016.
6. X. Deng et al. "Mind2Web: Towards a Generalist Agent for the Web." *NeurIPS*, 2023. arXiv:2306.06070.
7. Y. Zhang, T. Yu, D. Yang. "Attacking Vision-Language Computer Agents via Pop-ups." arXiv:2411.02391, 2024.
8. J. Sun et al. "AgentHijack: Benchmarking Computer Use Agent Robustness to Common Environment Corruptions." arXiv:2605.25707, 2026.
9. J. Yang et al. "GUI-Robust: A Comprehensive Dataset for Testing GUI Agent Robustness in Real-World Anomalies." arXiv:2506.14477, 2025.
10. M. Chen et al. "Evaluating Large Language Models Trained on Code." arXiv:2107.03374, 2021.
11. S. Yao et al. "τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains." arXiv:2406.12045, 2024.
12. C. Zhang et al. "UFO: A UI-Focused Agent for Windows OS Interaction." arXiv:2402.07939, 2024.
13. Y. Lu, J. Yang, Y. Shen, A. Awadallah. "OmniParser for Pure Vision Based GUI Agent." arXiv:2408.00203, 2024.

*References 7, 8, 9, 12 and 13 were checked against their arXiv abstract pages in December 2026. Confirm venue versions before camera-ready.*

---

## Appendix A. Safety contract

1. Chaos windows are created and owned by the benchmark process and titled `[DAB] …`.
2. No module writes to the registry or file system, changes privileges, or terminates user processes.
3. Every module implements `cleanup()`. The orchestrator calls it unconditionally, including after agent errors, and then verifies that no `[DAB]` window remains.
4. Every injection, failure and cleanup is logged with a timestamp to `chaos_events.jsonl`.
5. `UACFaker` never invokes real elevation; it is a dismissable topmost window owned by the benchmark.

Some *tasks* (not chaos modules) change per-user settings such as the theme or taskbar alignment, which is why real-agent runs belong in a disposable VM.

## Appendix B. Reproduction

```
pip install -e ".[dev,agents]"
python -m pytest                                    # harness and metric tests
python bench.py validate --tasks-dir tasks/         # 52 tasks
python scripts/exposure_experiment.py --reps 5          # Table 1
python scripts/exposure_experiment.py --reps 5 --sweep  # Table 2
python scripts/plot_exposure.py                         # Figure 2
python scripts/exposure_experiment.py --reps 5 --sweep \n    --conditions timed_p0.5,timed_p1 --out results/exposure_experiment/cleanup_recheck  # §7, defect 4
python scripts/audit_sessions.py results/session_*  # exposure, UAR/HAR audit

# Pre-registered real-agent study (docs/EXPERIMENT_PLAN.md); run in a VM
ant auth login                                      # or set ANTHROPIC_API_KEY
python bench.py run --agent noop        -n 3 --chaos-trigger step
python bench.py run --agent claude_cua  -n 3 --chaos-trigger step
python bench.py run --agent claude_a11y -n 3 --chaos-trigger step
python aggregate_results.py
python scripts/compare_agents.py results/session_A results/session_B
```
Session IDs, environment fingerprints and seeds are recorded in each session's `metrics.json`. The committed summaries (`results/exposure_experiment/*.md`) include the per-run seed-replay agreement and injection-to-step lags. `--reuse` re-summarises existing sessions without rerunning them.
