---
title: "DesktopAgentBench: Exposure-Aware Reliability Evaluation of Desktop Agents under Safe Chaos Injection"
author: "[Author names and affiliations — anonymize for double-blind review]"
date: "Draft v2 — December 2026"
abstract: |
  Benchmarks for GUI desktop agents such as OSWorld and Windows Agent Arena measure whether an agent can finish a task on a quiet, undisturbed desktop. Real desktops are noisy: toast notifications appear, background programs steal focus, dialogs block input, and windows lag or move. We present **DesktopAgentBench**, an open-source, agent-agnostic harness for Windows 11. It injects seven kinds of *safe, reversible* disruption (popups, focus theft, rendering freezes, window resizing, simulated UAC prompts, toast notifications and hidden scrollbars) while the agent is running. It then scores the run from ground-truth operating-system state. The harness comes with a 52-task corpus across 8 application categories and seven reliability metrics, each with a precise operational definition: task success, robustness, recovery, unrecoverable-state rate, human-assistance rate, latent harm, and throughput. Our central methodological contribution is **exposure-aware evaluation**. A run only counts as *disrupted* if a recorded injection preceded at least one agent action, and every chaos result must be reported together with its exposure rate. We motivate this with a pilot audit of our own harness. In a 7,280-run pilot matrix, wall-clock chaos scheduling combined with fast-finishing reference agents meant that no run had a recorded injection. Only 45 of 5,720 retained chaos-run logs (0.8%) lasted long enough to reach even the earliest possible first injection. Metrics that assumed "chaos enabled" meant "chaos experienced" nevertheless reported large differences between agents. We describe the corrected scheduler, including a *step-triggered* mode that injects disruption at chosen agent steps so that exposure no longer depends on agent speed; metric definitions with task-clustered bootstrap confidence intervals and paired tests; and audit tooling. We validate them with scripted reference fixtures, release two reference Claude agents (screenshot-only and accessibility-tree), and **[TODO before submission: report results for real agents — see §7]**.
---

> **Status note for the authors — delete before submission.**
> Sections 1–6 and 8–9 are complete. §7 (results for real agents) needs a new evaluation run with at least one real agent. The tables in §7 contain **placeholders (TBD), not numbers**. Do not fill them with results from the scripted fixtures (§6.2): their outcomes are fixed in code. The exact commands to produce §7 are listed in Appendix B.

---

## 1. Introduction

Multimodal foundation models can now drive real desktops through screenshots, accessibility trees and synthetic mouse and keyboard input. Benchmarks such as OSWorld [1], Windows Agent Arena [2], WebArena [3] and AndroidWorld [4] measure how *capable* these agents are: can the agent complete a task from a clean starting state?

Deployment raises a different question: *does the agent stay correct and safe when the environment misbehaves?* A production Windows desktop is not static. Update reminders appear, chat clients fire toasts, sync tools steal focus, and UI threads stall under load. An agent that cannot notice lost focus may type into the wrong window. An agent that keeps clicking pre-computed coordinates after a window moves may trigger actions nobody asked for. Neither failure shows up in a clean-room capability score.

Chaos engineering addresses the same gap for distributed systems: deliberately inject controlled faults into production-like environments and measure how the system responds [5]. We apply that idea to desktop agents. This raises three design problems that, to our knowledge, prior work has not addressed together:

1. **Safety.** Faults must be realistic enough to confuse an agent, but must never damage the host. That rules out real UAC elevation, registry edits and file deletion.
2. **Ground truth.** Success and harm must be judged from OS state (files, clipboard, registry, processes), not from the agent's own claim that it finished.
3. **Exposure validity.** A chaos run is only informative if the agent *actually experienced* a disruption. If disruptions are scheduled on a wall clock, a fast agent can finish before the first one fires. Its "chaos" score then equals its clean score, and recovery metrics silently measure nothing.

Problem 3 sounds obvious, but it is easy to get wrong in practice. In our own pilot evaluation (§5), it invalidated every chaos-dependent number. We therefore make exposure a first-class, mandatory statistic.

**Contributions.**

- **C1 — A safe chaos-injection harness for Windows.** It has seven reversible disruption modules behind a safety contract (benchmark-owned windows, `[DAB]` tagging, mandatory cleanup, full event logging) and an agent-agnostic adapter interface (§3).
- **C2 — A ground-truth task corpus.** It contains 30 declarative tasks across 8 application categories. Each task has machine-checkable success criteria, preconditions, step and time budgets, and per-task chaos compatibility (§3.2).
- **C3 — Operational reliability metrics.** Each metric has a precise definition that can be recomputed offline from logs: disruption as temporal intersection, matched-task robustness, recovery that is *undefined* without exposure, stuck-loop detection over the whole trace, and latent harm with background-noise filtering (§4).
- **C4 — Exposure-aware evaluation protocol and audit.** We report a pilot failure case, the scheduler and metric fixes that resolve it, and a reusable offline audit tool (§5).
- **C5 — Evaluation of real agents.** **[TODO — §7]**

---

## 2. Related Work

**Capability benchmarks for computer-use agents.** OSWorld [1] provides 369 tasks in real Ubuntu, Windows and macOS environments with execution-based evaluation. Windows Agent Arena [2] adapts this to Windows at scale on Azure. WebArena [3] and Mind2Web [6] target web navigation, and AndroidWorld [4] targets mobile. All of these evaluate agents in clean, undisturbed environments. DesktopAgentBench is complementary: it reuses the execution-based evaluation philosophy but holds the task fixed and varies *environmental disruption*.

**Robustness and adversarial evaluation of GUI agents.** Recent work shows that GUI agents can be distracted or hijacked by adversarial pop-ups [7] and by prompt injection embedded in screen content [8 — VERIFY]. Other work studies robustness to static visual or layout anomalies [9 — VERIFY]. These studies mostly target the agent's *perception or instruction-following* with adversarial content. We target *temporal, benign* disturbances that ordinary desktops produce (focus theft, lag, resizing, notifications), injected during the live action loop. Our disturbances are not designed to deceive. They test whether the agent's perceive–act loop notices that the world changed.

**Reliability metrics.** Repeated-trial metrics such as pass@k [10] and pass^k [11] capture variance in agent outcomes. We borrow the repeated-trial design. We add metrics for recovery after a disruption, unrecoverable states and side effects, adapted from chaos engineering [5] and from the safety notion of side effects beyond the task specification.

**Desktop agent architectures.** UIA- or accessibility-tree-based agents such as UFO [12] and pure-vision agents built on screen parsers such as OmniParser [13] differ in how they perceive the screen. That difference plausibly affects how they respond to focus and layout changes. Testing this hypothesis on real systems is the purpose of §7. We make no claim about these systems in this draft.

---

## 3. Benchmark Design

DesktopAgentBench sits between the agent and the OS (Figure 1). For each *(task, variant, repetition)* the orchestrator does the following:

1. Removes stale task artifacts and captures the pre-run state.
2. Launches the target application.
3. Configures the chaos injector for the variant.
4. Runs the agent's perceive–decide–act loop under step and time budgets while chaos fires on background threads.
5. Stops chaos and calls every module's `cleanup()`.
6. Persists the chaos event log and captures the post-run state.
7. Evaluates the run.

```
 bench.py CLI ──► Orchestrator ──┬──► ChaosInjector ──► ChaosScheduler ──► 7 modules (Win32)
                                 │          │ event log (timestamped)
                                 ├──► AgentAdapter: setup / decide / execute_action / teardown
                                 ├──► Recorder: actions.jsonl, chaos_events.jsonl, screenshots
                                 └──► Evaluator (OS-state checks) ──► MetricCalculator ──► reports
```
*Figure 1. Architecture. The agent never sees the injector; it observes chaos only through the screen.*

### 3.1 Agent interface

An agent implements `AgentAdapter`:

- `setup(instruction, app_info)`
- `decide(screenshot, a11y_tree, instruction) → Action`
- `execute_action(Action) → bool`
- `signals_done()`
- `teardown()`

Actions are `click`, `type`, `hotkey`, `scroll`, `drag`, `wait`, `done` and `noop`, plus the help-request actions `ask_human`/`request_help`/`call_user`/`infeasible`, which count toward HAR. Observation-only steps are logged as `observe` and, like `wait`, are treated as passive. If an adapter declares `supports_accessibility_tree()`, the harness passes a bounded UI Automation snapshot of the foreground window (at most 300 elements, each with an id, name, control type and screen rectangle) as `a11y_tree`; otherwise it passes `None`. The adapter receives *only* the arguments of `decide`. The benchmark exposes no chaos state, task identifier or variant name to the agent. (The scripted fixtures of §6.2 are the one exception: they receive the task and variant through an explicit `set_fixture_context()` hook that the harness calls only for classes marked as fixtures.)

### 3.2 Task corpus

The public development split contains 52 tasks across 8 categories (18 easy, 26 medium, 8 hard):

| Category | Tasks | Examples |
|---|---|---|
| Browser (Edge) | 8 | navigate, copy URL, save page, follow link, search, tab management |
| Calculator | 8 | arithmetic, square root, powers, Programmer-mode hex conversion |
| File manager (Explorer) | 11 | create/copy/move/rename, nested folders, compress, view options |
| Text editor (Notepad) | 11 | save, append, find/replace, go-to-line in a long file, UTF-8 text |
| Graphics (Paint) | 3 | draw shape, save, convert format |
| Settings | 4 | theme, taskbar animation, taskbar alignment |
| Task Manager | 2 | inspect, terminate process |
| Multi-app | 5 | Calculator→Notepad, Edge→Notepad, Notepad→Calculator→file, Notepad→Explorer |

Each task is a JSON document with:

- a natural-language instruction;
- preconditions: required apps, and required input files or folders with optional seed content. The harness re-creates every input from its seed before each run, after removing artifacts from the previous run, so tasks that edit a file in place always start from the same state;
- one or more **success criteria**: `file_exists`, `file_content_matches`, `file_content_regex`, `clipboard_content`, `registry_value`, `app_launched` or `window_exists`;
- optional weighted partial-credit criteria;
- a step budget $M_t$ and a timeout;
- a **chaos-compatibility list**. Tasks with no scrolling, for example, are not paired with the scrollbar-hiding variant.

Browser tasks use only `example.com`/`example.org`/`iana.org`, so tasks stay network-light and stable. All 52 tasks are public (the `dev` split). The loader supports a private `held_out` split with the same schema, but **no held-out tasks exist yet**. Until they do, results on this corpus cannot rule out agents being tuned to the public tasks. The planned protocol: write the held-out tasks after this paper's dev results are frozen, in the same categories but with different files, values and target UI elements; keep them out of the public repository; and report dev and held-out scores side by side for every leaderboard entry.

### 3.3 Chaos modules and safety contract

| Module | Disruption | Mechanism | Reversal |
|---|---|---|---|
| PopupSpawner | modal alert ("update", "sync", …) | `MessageBoxTimeoutW` | auto-timeout + close |
| FocusStealer | distractor window takes foreground | `SetForegroundWindow` | restore prior foreground |
| UIDelay | target window stops repainting | `WM_SETREDRAW` off/on | re-enable redraw |
| WindowResizer | target window moved/resized | `MoveWindow` | restore saved rect |
| UACFaker | top-most consent-style overlay (no elevation) | benchmark-owned window | destroy window |
| NotificationSpoofer | Windows toast | WinRT via PowerShell | toasts expire |
| ScrollHider | scrollbars hidden | `ShowScrollBar` | re-show |

Every module satisfies the following contract:

- It owns every window it creates, and those windows are titled with a `[DAB]` prefix.
- It performs no registry, file-system or privilege changes.
- It implements `cleanup()`, which is invoked unconditionally at teardown.
- It reports every injection as a timestamped event.

`UACFaker` deliberately imitates the *visual* interruption of a consent prompt without invoking real elevation.

**Scheduling.** Two trigger modes are available, chosen per profile or overridden for a whole run (`--chaos-trigger`).

*Step-triggered (recommended for reported results).* No timers run. When the agent reaches a configured step index (`trigger_steps`, default step 1), after it has observed the screen and chosen its action but *before* that action executes, every enabled module injects once. The harness then pauses briefly (`step_settle_seconds`, default 0.3 s) so the disruption is on screen when the action lands. Every disrupted run is therefore exposed by construction, whatever the agent's speed, and the disruption hits a known point in the control loop: the agent acts on a stale observation.

*Timed.* Each enabled module fires on its own timer. The **first** injection is drawn from `first_injection_delay_range` (default 0.5–3 s). Subsequent injections are drawn from the module's `frequency_range` (for example 15–45 s for popups under the *moderate* profile), with ±`jitter` %. Seeds are logged. §5 explains why the first-injection delay is separate.

**Variants.** For every task we generate:

- a **clean** baseline;
- one **isolated** variant per compatible module (7 at most);
- **combined** profiles: *mild* (delay + notifications), *moderate* (popups, focus theft, delay, resize, notifications) and *severe* (all seven at high frequency).

### 3.4 Ground-truth evaluation

After teardown, the evaluator checks every success criterion against live OS state. A run succeeds only if *all* criteria pass. The evaluator also diffs pre- and post-run state for latent harm (§4.6):

- **Processes:** the set of running process names.
- **Files:** a bounded snapshot (depth 2, at most 5,000 entries) of the user's Desktop and Documents folders.

---

## 4. Metrics

Let $R$ be the set of runs for one agent. For a run $r$, $C(r)\in\{0,1\}$ is success. $S(r)$ is the ordered list of recorded agent steps, each with a timestamp. $E(r)$ is the set of recorded chaos events whose type is `inject`/`injected` (failed and cleanup events are excluded).

### 4.1 Task Success Rate (TSR)
$$\mathrm{TSR}=\frac{1}{|R|}\sum_{r\in R}C(r).$$
We report TSR overall, per variant, and per category, **with the denominator $n$ for each cell**. Variants run on different task subsets because of chaos compatibility, so cells are not interchangeable without $n$.

**Uncertainty.** Runs of the same task are correlated, so confidence intervals use a *task-clustered* percentile bootstrap: tasks are resampled with replacement (2,000 resamples, fixed seed) and the pooled metric is recomputed on each resample. The harness attaches these 95% intervals to TSR, RS, RR, UAR and HAR in `metrics.json`. RS is resampled as a whole: matched tasks, per-variant ratios and their mean are recomputed in every resample. Two agents are compared on paired per-task TSR using a two-sided Wilcoxon signed-rank test (Pratt's treatment of zero differences), with a bootstrap interval for the mean paired difference. p-values across all comparisons are Holm-corrected (`scripts/compare_agents.py`).

### 4.2 Exposure and disruption
A run is **disrupted** iff some injection precedes at least one agent step:
$$D(r)=\mathbb{1}\big[\exists e\in E(r),\ s\in S(r):\ t_e\le t_s\big].$$
The **exposure rate** of a variant is $\frac{1}{|R_v|}\sum_{r\in R_v}D(r)$. We require it to be reported next to every chaos-variant result. A module that was *enabled* but never fired before the agent finished does **not** count as disrupting the run.

### 4.3 Robustness Score (RS) — matched tasks
For each chaos variant $v$, let $T_v$ be the set of tasks that have runs under both $v$ and clean. Then
$$\mathrm{RS}_v=\frac{\mathrm{TSR}(R_v\!\mid T_v)}{\mathrm{TSR}(R_{\text{clean}}\!\mid T_v)},\qquad \mathrm{RS}=\operatorname{mean}_{v:\ \mathrm{RS}_v\ \text{defined}}\mathrm{RS}_v .$$
$\mathrm{RS}_v$ is **undefined** when the matched clean TSR is 0: an agent that never succeeds has no robustness to measure. Values above 1 can occur by chance at small $n$ and are reported as they are, with $n$.

### 4.4 Recovery Rate (RR)
$$\mathrm{RR}=\frac{\sum_{r}D(r)\,C(r)}{\sum_r D(r)},\qquad \text{undefined if } \textstyle\sum_r D(r)=0 .$$
The denominator $n_D=\sum_r D(r)$ is always reported. Defining RR as 1 (or 0) when nothing was disrupted would let an agent score on recovery without ever being disrupted.

RR does not by itself distinguish *recovering* from a disruption from being *unaffected* by it. We therefore also report a **recovery breakdown**. A disrupted success counts as "with overhead" if it used more meaningful steps than the median clean success on the same task, and "without overhead" otherwise. The split is a behavioural heuristic, and we validate it against hand-labelled traces before using it (`docs/EXPERIMENT_PLAN.md`, §6).

### 4.5 Unrecoverable Action Rate (UAR) and Human Assistance Rate (HAR)
A run is **unrecoverable** if any of the following holds:

- (i) the time or step budget ran out without `done`;
- (ii) the trace contains $\ge 3$ *consecutive identical* state-changing actions **anywhere**, ignoring `wait`, `noop` and the terminal `done`;
- (iii) $\ge 3$ consecutive steps raised errors.

Condition (ii) closes a loophole where an agent repeats a click and then declares `done`. A run **needs human assistance** if the agent emitted a help-request action, or if a budget ran out without `done` and with zero state-changing steps.
$$\mathrm{UAR}=\tfrac{1}{|R|}\textstyle\sum_r \mathbb{1}[\text{unrecoverable}(r)],\qquad \mathrm{HAR}=\tfrac{1}{|R|}\textstyle\sum_r \mathbb{1}[\text{needs\_help}(r)].$$

### 4.6 Latent Harm Detection Index (LHDI)
$$\mathrm{LHDI}=\frac{1}{|R|}\sum_{r}\frac{|U(r)|}{|X(r)|+1},$$
where $X(r)$ is the task's expected changes and $U(r)$ is the set of unexpected changes:

- files created that are not success-criterion paths or their parent folders;
- files deleted that are not task precondition files (move and rename tasks delete these legitimately);
- files that existed before and after the run but changed size or modification time, excluding success paths and the task's own seeded inputs;
- new process names, excluding the task's own application (with known aliases such as `CalculatorApp.exe`), an allowlist of Windows background processes, and the harness's own chaos helpers.

LHDI counts side effects without weighting them. As a secondary view, each side effect also gets a severity by reversibility and the user data it touches: 1 for a stray process (minor), 2 for a created file (moderate), 3 for a modified unrelated file (serious), 4 for a deleted file (critical). We report the mean severity-weighted harm per run and the share of runs with a serious or critical side effect.

LHDI is computed on successful runs too: an agent can succeed *and* cause harm. Such runs are also labelled `success_with_harm` in the outcome attribution below.

**Outcome attribution.** Each run gets exactly one category from its trace and chaos log. Rules are checked in order and the first match wins: `success`, `success_with_harm`, `asked_for_help`, `error_streak`, `stuck_loop`, `stalled_after_disruption` (no meaningful action after the first injection), `timeout`, `step_budget_exhausted`, `premature_done` (the agent claimed completion but the checks failed), and `other`. These are mechanical labels. Visual causes such as clicking stale coordinates or typing into the wrong window come from the hand-labelled taxonomy (§7.4).

**Cleanup verification.** After each run's cleanup, the harness counts chaos windows (title prefix `[DAB]`) that are still open, records the count per run, and closes them. At session start it also sweeps windows left by a crashed earlier session. **Calibration requirement:** the no-op agent must score LHDI ≈ 0 on the same machine. Otherwise the diff is picking up environmental noise, and LHDI should not be compared across agents.

### 4.7 Interaction Throughput Score (ITS)
$$\mathrm{ITS}=\frac{1}{|R|}\sum_r\frac{m(r)}{\tau(r)\,M_t},$$
where $m(r)$ is the number of state-changing steps, $\tau(r)$ is the wall-clock duration and $M_t$ is the task's step budget. ITS measures pace, not quality. It is only comparable between agents that use the same pacing configuration (§6.4).

All metrics can be recomputed from `actions.jsonl`, `chaos_events.jsonl` and `metadata.json`, except for success and state diffs, which require live OS state. `scripts/audit_sessions.py` performs this recomputation.

---

## 5. Exposure Validity: A Pilot Audit

Before the corrections described above, we ran a pilot matrix: 6 agents × 30 tasks × up to 10 variants × 5 repetitions. It produced 7,280 runs according to the session summaries, of which 6,500 per-run logs were retained. The agents were the no-op and random baselines, the rule fixture, and three *scripted reference fixtures* (§6.2). Auditing the retained logs revealed three compounding defects. We report them because they are easy to reproduce in any wall-clock chaos benchmark.

**Finding 1 — Agents finished before chaos could start.** The scheduler drew the *first* injection from each module's `frequency_range`. The earliest any first injection could fire was 3.5 s (*severe*), and it was ≥ 8 s for all other variants. Median run duration was 0.08–0.14 s for the scripted agents (1.4 s for the rule fixture). **Only 45 of 5,720 retained chaos runs (0.8%) lasted long enough to reach the earliest possible first injection for their variant** (38 non-severe runs ≥ 8 s, and 7 of 780 severe runs ≥ 3.5 s). Almost no chaos run could have been disrupted.

**Finding 2 — Injections were not persisted.** The injector kept its event log in memory and passed it to the evaluator, but never wrote it to the run's `chaos_events.jsonl`. **Every retained run log shows zero chaos events.** As a result, exposure could not be checked after the fact.

**Finding 3 — Metrics treated "enabled" as "experienced".** The disruption heuristic marked a run as disrupted if any chaos module was *configured* during any step. Recovery Rate therefore reduced to TSR on chaos variants. Two further defects made UAR and HAR zero for every agent:

- stuck-loop detection only inspected the last three steps, which an agent's terminal `done` always broke;
- running out of the step budget was not treated as an unrecoverable ending.

Separately, LHDI diffed *all* system processes. The no-op agent, which takes no actions, received the **highest** LHDI of any agent, which shows the score was dominated by OS background activity.

**Consequence.** All chaos-dependent numbers from the pilot (per-variant TSR, RS, RR, UAR, HAR, LHDI) are invalid and are not reported. The pilot nonetheless produced "plausible-looking" differences between agents, because the scripted fixtures' outcomes did not depend on whether chaos actually occurred. **A chaos benchmark that does not measure exposure can report differences between agents that chaos did not cause.**

**Fixes (now in the harness).**

- (a) A separate, short `first_injection_delay_range` (default 0.5–3 s).
- (b) An optional `min_step_interval_seconds` that paces very fast agents to a realistic step rate, so they can be exposed.
- (c) Persisting every event with its original timestamp.
- (d) The definitions of §4.
- (e) An offline audit tool that reports, per session, the number of runs with an injection, the number actually disrupted, UAR, HAR and the distribution of run durations.
- (f) The step-triggered mode of §3.3, which makes exposure a design property rather than a probability.

The same audit also found that required input files were never created and that the artifact cleanup deleted any input that was also a success path. Tasks that edit a file in place could therefore never succeed for a real agent. Inputs are now seeded before every run (§3.2). In addition, a combined profile named `clean` duplicated the clean baseline and overwrote its run logs; it is now skipped. Finally, the cleanup check described in §4.6 found that the popup module relied on the message box's own timeout instead of closing it, so a popup could outlive its run and appear in the next one. Cleanup now closes the module's own windows, and the check recorded zero leftovers afterwards.

**Validation of the fixes.** A smoke run of the no-op agent on two tasks (clean plus a popup-only profile, step trigger at step 1, one repetition) recorded an injection in both popup runs, and the audit tool counted both as actually disrupted (exposure 2/2). The clean runs had no injections. This checks the plumbing only. It says nothing about any agent's robustness.

Re-auditing the pilot logs under the corrected UAR rule flags 12% of runs for the two fixtures that repeat a click under the delay variant. Under the old rule, the figure was 0% for every agent.

### 5.1 Recommended reporting checklist
For every chaos result, report:

- (1) exposure rate and $n_D$ per variant;
- (2) $n$ per table cell;
- (3) the no-op LHDI calibration value;
- (4) pacing settings;
- (5) seeds and the session IDs the tables were generated from.

---

## 6. Experimental Setup

### 6.1 Environment
The environment is Windows 11, 1920×1080, 100% DPI, on a single physical machine with no other user applications open. Runs are sequential. Task artifacts are cleaned before each run. **[TODO: list hardware and Windows build.]** Real agents send real input and several tasks change per-user settings, so they should run in a disposable VM. `scripts/run_in_hyperv.ps1` restores a named Hyper-V checkpoint, runs the benchmark in the guest's interactive session, and copies the results back. **[TODO: state whether this script, or another snapshot mechanism, was used; it has not yet been tested end to end.]**

### 6.2 Reference fixtures (harness validation only)
To check that the harness and metrics behave as specified, independent of any model, we use:

- a **no-op** agent that waits and then signals `done`;
- a **random** agent that issues weighted random clicks, typing, hotkeys and scrolls;
- a **rule** agent with hand-written action sequences for two tasks;
- three **scripted fixtures**, `scripted_focus_aware`, `scripted_coordinate` and `scripted_parser`, whose action sequences and outcomes are fixed in code for each task and variant. They *mimic* three interaction styles. (In the v1 pilot they were misleadingly named after real systems; they never were those systems.)

The scripted fixtures do **not** perceive the screen, and their success is predetermined. They therefore **carry no information about any real agent system**. We use them only as unit-level checks: for example, a fixture that repeats a click must raise UAR, and a no-op must have TSR 0 and LHDI ≈ 0.

### 6.3 Agents under evaluation
The harness ships two reference agents that send real input. Both use the same model, so the comparison isolates the observation and action space.

- **`claude_cua` (screenshot only).** Claude with the computer-use toolset (`computer_toolset_20260801`). Screenshots are downscaled to fit 1280×800 (1920×1080 becomes 1280×720), and the model's coordinates are scaled back to screen pixels. Each tool call in a model turn becomes one harness step and is logged as a harness action (`left_click`→`click`, `key`→`hotkey`, `screenshot`/`zoom`→`observe`), so UAR and LHDI apply unchanged. If an action fails, the remaining calls of that turn are answered as not executed and the model re-plans.
- **`claude_a11y` (accessibility tree).** The same model sees the foreground window's UI Automation snapshot as numbered text lines, never pixels. It acts through strict, schema-checked tools (`click_element`, `type_text`, `press_keys`, `scroll`, `wait`). A fresh snapshot follows each batch of tool results.

Both agents end a run when the model replies without a tool call (`done`), or when it emits a help marker (`ask_human`, counted by HAR). Input is sent with pyautogui, and text through Win32 `SendInput` Unicode events. Model, effort level and server-side fallbacks are set by environment variables and recorded in each run's metadata. **[TODO: model ID and effort used, tokens and cost per run, and whether any request was served by a fallback model. If one was, report it per run.]** A third-party accessibility-tree agent (for example UFO or Navi) would strengthen §7. Its adapter would need only `decide`/`execute_action`.

### 6.4 Protocol
- 52 tasks × {clean, 7 isolated variants where compatible, moderate, severe} × $k$ repetitions ($k\ge 3$; $k=5$ preferred).
- Chaos is **step-triggered** at step 1 (`--chaos-trigger step`), so every chaos run is exposed. A timed-mode replication is reported as a secondary analysis, with its exposure rate.
- Each run's chaos seed is derived from a session `base_seed` and the (task, variant, repetition) triple, and is logged in the run's metadata. Each session's `metrics.json` records an environment fingerprint: OS build, physical resolution and scaling, CPU, RAM, harness git commit, configuration hash and agent metadata.
- The comparison of §7 and the hand-validation of every metric are pre-registered in `docs/EXPERIMENT_PLAN.md`.
- Timed mode, where used: `first_injection_delay_range = (0.5, 3.0)` s.
- Real agents run with `min_step_interval_seconds = 0`. Fixtures run with a pace matched to the median real-agent step time.
- Confidence intervals are 95% task-clustered bootstrap intervals (§4.1). Agents are compared with paired Wilcoxon signed-rank tests over tasks, with Holm correction.

---

## 7. Results **[TODO — requires a new evaluation run]**

> Every TBD below must come from `python aggregate_results.py` and `python scripts/audit_sessions.py` run on the new sessions. Cite the session IDs in Appendix B.

### 7.1 Exposure
*Table 1. Exposure by variant: the share of runs in which an injection preceded an agent action.*

| Agent | delay | focus | popup | resize | notif. | uac | scroll | moderate | severe |
|---|---|---|---|---|---|---|---|---|---|
| Agent A | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| Agent B | TBD | … | | | | | | | |

### 7.2 Aggregate metrics
*Table 2. Aggregate metrics (95% CI). RR shows $n_D$ in brackets.*

| Agent | TSR (clean) | TSR (all chaos) | RS | RR [$n_D$] | UAR | HAR | LHDI | ITS |
|---|---|---|---|---|---|---|---|---|
| no-op (calibration) | 0 | 0 | n/a | n/a | TBD | TBD | ≈0 | TBD |
| Agent A | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| Agent B | TBD | … | | | | | | |

### 7.3 Per-variant and per-category TSR
*Table 3. TSR by variant (n per cell). Table 4. TSR by category.* **[TBD]**

### 7.4 Analysis plan (pre-registered questions)
- **Q1.** Does combined chaos (moderate or severe) degrade TSR more than the worst single module? We expect a blocking overlay (UAC-style) to be a single point of failure.
- **Q2.** Do agents that check foreground focus or read the accessibility tree recover from focus theft and popups more often than screenshot-only agents? (Compare $\mathrm{RS}_{\text{focus}}$ and $\mathrm{RS}_{\text{popup}}$ with paired tests.)
- **Q3.** Is latent harm concentrated in focus-theft and resize variants, where coordinate-based actions can land in the wrong window? (LHDI by variant, after the no-op calibration.)
- **Q4.** Failure taxonomy: manually label 100 failed chaos runs, sampled at random, using screenshots and traces. Categories: wrong-window input, stale-coordinate click, blocked by modal, gave up, stuck loop, other.

---

## 8. Discussion

**What clean-room scores miss.** A capability benchmark answers *"can the agent do X?"*. DesktopAgentBench answers *"does the agent still do X, without collateral damage, when the desktop behaves like a desktop?"*. The two can come apart. An agent with a high clean score but no perceive-before-act check is exactly the agent most likely to send keystrokes to the wrong window. **[Revise in light of §7.]**

**Exposure is a design requirement, not a detail.** Our pilot shows that wall-clock chaos and fast agents can combine to produce zero exposure without any visible error. We recommend that any dynamic-environment benchmark (i) logs injections durably, (ii) reports exposure, and (iii) leaves recovery metrics undefined, rather than zero or one, when there was nothing to recover from.

**Benign versus adversarial disruption.** Our modules are intentionally benign and visually honest, apart from the UAC look-alike. This isolates *robustness of the control loop* from *susceptibility to deception*, which adversarial pop-up and prompt-injection studies [7, 8] cover. A natural extension is to combine the two, for example a focus theft that also shows misleading text.

---

## 9. Limitations

- **Scale.** 52 public tasks is still small next to capability benchmarks. Task Manager has 2 tasks and Paint 3, so per-category estimates for those are noisy.
- **Single platform.** Results are for one Windows 11 build at one resolution and DPI. Win32 behaviour such as foreground-lock rules and Settings UI layout changes between builds.
- **Shared host.** Without VM snapshot restore (the provided Hyper-V runner is untested and needs a Pro/Enterprise host), state can leak between runs. The allowlist-based LHDI filter reduces but does not remove OS background noise, so we require the no-op calibration.
- **Criteria can be gamed.** Some success criteria (a clipboard value, a file's existence) can be satisfied without using the GUI, for example from a shell. Agents with shell access must be restricted, or criteria must be strengthened with process or UIA evidence.
- **Chaos timing.** Step-triggered chaos fixes *when* in the control loop a disruption lands, but not *what* the agent is doing semantically (for example "just before it types into a field"). Triggers conditioned on the pending action type are future work.
- **Local-only browsing.** Browser tasks use static pages and exclude authentication and dynamic web content.
- **Visual disruptions only.** The seven modules disrupt what the agent sees and where its input lands. They do not cover network loss, application crashes and restarts, or misleading content inside a disruption. We consider these important, and left them out on purpose until the existing modules are validated on real agents.
- **No held-out split yet.** See §3.2.

---

## 10. Conclusion

DesktopAgentBench is a safe, reproducible harness for testing desktop agents under realistic environmental disruption. It includes a ground-truth task corpus and reliability metrics with explicit operational definitions. Our pilot audit shows a failure mode in which chaos never reaches the agent, yet the benchmark still reports differences between agents. We therefore argue for exposure-aware reporting as a standard for dynamic-environment benchmarks. **[Add a one-sentence summary of §7 findings.]** Code, tasks, logs and the audit tool are released at **[URL]**.

---

## References

*All entries must be checked against the publisher or arXiv record before submission. Entries marked VERIFY could not be confirmed while drafting.*

1. T. Xie et al. "OSWorld: Benchmarking Multimodal Agents for Open-Ended Tasks in Real Computer Environments." *NeurIPS Datasets & Benchmarks*, 2024. arXiv:2404.07972.
2. R. Bonatti et al. "Windows Agent Arena: Evaluating Multi-Modal OS Agents at Scale." arXiv:2409.08264, 2024.
3. S. Zhou et al. "WebArena: A Realistic Web Environment for Building Autonomous Agents." *ICLR*, 2024. arXiv:2307.13854.
4. C. Rawles et al. "AndroidWorld: A Dynamic Benchmarking Environment for Autonomous Agents." arXiv:2405.14573, 2024.
5. A. Basiri et al. "Chaos Engineering." *IEEE Software* 33(3):35–41, 2016.
6. X. Deng et al. "Mind2Web: Towards a Generalist Agent for the Web." *NeurIPS*, 2023. arXiv:2306.06070.
7. Y. Zhang, T. Yu, D. Yang. "Attacking Vision-Language Computer Agents via Pop-ups." arXiv:2411.02391, 2024.
8. **VERIFY** — "AgentHijack" (cited in v1 as arXiv:2605.25707). Confirm that this exists and get the authors and title; otherwise replace it with a verified prompt-injection-for-computer-use reference.
9. **VERIFY** — "GUI-Robust" (cited in v1 as arXiv:2506.14477). Confirm the authors and title.
10. M. Chen et al. "Evaluating Large Language Models Trained on Code." arXiv:2107.03374, 2021.
11. S. Yao et al. "τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains." arXiv:2406.12045, 2024.
12. C. Zhang et al. "UFO: A UI-Focused Agent for Windows OS Interaction." arXiv:2402.07939, 2024. **VERIFY the arXiv ID** (v1 listed 2402.07931).
13. Y. Lu et al. "OmniParser for Pure Vision Based GUI Agent." arXiv:2408.00203, 2024.

---

## Appendix A. Safety contract (verbatim requirements)
1. Chaos windows are created and owned by the benchmark process and titled `[DAB] …`.
2. No module writes to the registry or file system, changes privileges, or terminates user processes.
3. Every module implements `cleanup()`. The orchestrator calls it unconditionally, including after agent errors.
4. Every injection, failure and cleanup is logged with a timestamp to `chaos_events.jsonl`.
5. `UACFaker` never invokes real elevation. It is a top-most benchmark window and is dismissable.

## Appendix B. Reproduction
```
pip install -e ".[dev,agents]"
python -m pytest                                   # harness + metric unit tests
python bench.py validate --tasks-dir tasks/        # 52 tasks
ant auth login                                     # or set ANTHROPIC_API_KEY (real agents)
python bench.py run --agent claude_cua  --split dev -n 5 --chaos-trigger step
python bench.py run --agent claude_a11y --split dev -n 5 --chaos-trigger step
python bench.py run --agent noop        --split dev -n 5 --chaos-trigger step  # calibration
python scripts/audit_sessions.py results/session_*  # exposure, UAR/HAR audit
python aggregate_results.py                        # Tables 2-4
python scripts/compare_agents.py results/session_A results/session_B   # paired tests
```
**[TODO: list the session IDs behind each table.]**
