# DesktopAgentBench: Project Summary

*How to describe the project accurately, for example on a resume, in a portfolio or in an interview. Keep this in step with the README's status line.*

## One-line description

DesktopAgentBench is an agent-agnostic framework for benchmarking how reliably AI desktop agents complete tasks and recover when the Windows UI is disrupted: pop-ups, focus theft, application delays, window resizing and interrupted workflows.

## Short description

DesktopAgentBench evaluates the robustness and recovery of AI desktop agents under realistic, controlled UI disruption. Any agent plugs in through a common adapter. While the agent works, a chaos engine injects safe, reversible disruptions, and an evaluator scores the run from real operating-system state (files, clipboard, registry, processes). It reports:

- task success and robustness;
- recovery rate;
- unrecoverable failures;
- human-intervention rate;
- latent harm (unintended side effects);
- throughput.

Each metric comes with confidence intervals and the share of runs that were actually disrupted.

**Status:** the infrastructure is complete and tested, and real-agent results are pending.

## Resume entry

**DesktopAgentBench | AI Agent Reliability & Robustness Benchmarking Framework** (Python, Win32, UI Automation, Claude API)

- Built an agent-agnostic framework to benchmark AI desktop agents on Windows 11 under unpredictable UI conditions. It ships a 52-task corpus across 8 application categories, and every run is scored from ground-truth OS state rather than the agent's own report.
- Designed 7 safe, reversible chaos modules: pop-ups, focus theft, rendering delays, window resizing, simulated consent prompts, notifications and hidden scrollbars. A step-triggered mode injects disruption at a chosen point in the agent's control loop, so every disrupted run is exposed by design.
- Implemented 7 reliability metrics: task success, robustness, recovery, unrecoverable actions, human assistance, latent harm and throughput. They come with task-clustered bootstrap confidence intervals and paired Wilcoxon tests with Holm correction.
- Audited my own pilot evaluation and found that disruptions had never reached the agents and the baselines were scripted. I withdrew the results, redesigned the metrics to be exposure-aware, and documented the failure mode as a methodological contribution.
- Integrated two reference agents on the Claude API, one working from screenshots and one from the accessibility tree, plus JSONL event logging and an offline audit tool for reproducibility. The suite has 171 unit tests.

Shorter version (3 bullets):

- Built an agent-agnostic Windows benchmark (52 tasks, 7 disruption types, 7 reliability metrics) that scores AI desktop agents from real OS state under controlled UI chaos.
- Made evaluation exposure-aware: step-triggered injection, durable event logs, an offline audit, and bootstrap CIs with paired significance tests.
- Found and fixed invalid results in my own pilot (chaos never reached the agents), withdrew them, and rebuilt the methodology.

## What makes it technically interesting

| Component | Purpose | Talking point |
|---|---|---|
| Agent adapter | One interface for any desktop agent | Screenshot-only and accessibility-tree agents plug in the same way; the harness exposes no chaos state to the agent. |
| Chaos engine | Controlled, reversible UI disruption | Win32-level (`MessageBoxTimeout`, `SetForegroundWindow`, `WM_SETREDRAW`, `MoveWindow`); each module owns its windows and cleans up unconditionally. |
| Step trigger | Guarantees exposure | Fires after the agent decides and before its action lands, so the agent acts on a stale view of the screen. |
| Evaluator | Ground-truth scoring | Checks files, clipboard, registry and windows after the run; detects stuck loops anywhere in the trace and diffs files and processes for side effects. |
| Metrics engine | Reliability, not just success | Recovery is *undefined* when nothing was disrupted, rather than scored as 0 or 1; robustness compares matched tasks only. |
| Statistics | Honest uncertainty | Bootstrap resamples tasks, not runs, because runs of the same task are correlated. |
| Logger and audit | Reproducibility | Every step and injection is timestamped in JSONL, so all metrics can be recomputed offline. |

## Claims to avoid

| Don't say | Say instead |
|---|---|
| "Showed that agent X is more robust than agent Y" | "Built the infrastructure to measure that; real-agent evaluation is pending." |
| "Evaluated UFO, Claude and OmniParser" | Nothing. Those v1 baselines were scripted stand-ins, and their results are withdrawn. |
| "7,280 runs" or any v1 number | Don't cite v1 numbers (see `docs/V1_RESULTS_WITHDRAWN.md`). |
| "Fully deterministic experiments" | "Chaos seeds are derived per run from a base seed and logged; real agents themselves are not deterministic." |
| "Evaluator compares agent actions to expected outcomes" | "Evaluator checks the final OS state against task success criteria." |
| "VM-isolated runs" | "Includes a Hyper-V isolation script (not yet tested end to end)." |

## Viva and interview questions, with honest answers

1. **Why chaos engineering for desktop agents, when benchmarks like OSWorld and Windows Agent Arena already test GUI task completion?**
   Those benchmarks ask "can the agent do X on a quiet desktop?". Real desktops interrupt: dialogs, focus theft, lag. This asks "does it still do X, without collateral damage, when the desktop misbehaves?" The two scores can come apart, so they are complementary.

2. **How do you guarantee an agent was actually exposed to a disruption?**
   In step-triggered mode, injection happens inside the control loop: after the agent decides step *k*, before its action executes. So every chaos run is exposed by construction. Every injection is also written with a timestamp to `chaos_events.jsonl`, and a run only counts as *disrupted* if an injection precedes one of its recorded steps. `scripts/audit_sessions.py` checks this offline.

3. **How do you tell recovery from simply finishing without being affected?**
   RR alone can't, and I say so. The report adds a *recovery breakdown*: disrupted successes that needed more steps than the median clean success on the same task (extra work, consistent with handling the disruption) versus those that didn't (unaffected, or recovered at no cost). It's a heuristic, so the experiment plan validates it against hand-labelled traces before relying on it.

4. **Why seven metrics? Don't they overlap?**
   Some are related by design. RS and RR both depend on success under chaos, and UAR feeds into failure. They answer different questions, though: how much success drops (RS), whether disrupted runs still succeed (RR), how often the agent gets stuck (UAR) or asks for help (HAR), and whether it causes collateral damage (LHDI). Whether each one adds information beyond TSR is an empirical question, and the experiment plan checks it (for example by correlating ITS with TSR).

5. **How do you stop an agent from satisfying the success criteria directly, e.g. writing the file from a shell?**
   Currently by restricting the agents' action space. The reference agents can only click, type, press keys and scroll; they have no shell. Some checks (a clipboard value, a file's existence) could be gamed by an agent with a shell. That's a documented limitation, and the fix is to add process or UI Automation evidence to the checks.

6. **How do you separate unintended agent actions from OS background activity?**
   LHDI diffs processes and files before and after the run. It filters an allowlist of background processes, the harness's own helper processes, the task's expected app and paths, and the task's own input files. A no-op agent run under identical conditions must score LHDI ≈ 0. If it doesn't, the filtering isn't good enough and LHDI isn't reported. VM snapshot restore between runs removes most residual noise.

7. **Why were the first results invalid, and what exactly changed?**
   Three compounding problems:
   - Chaos was scheduled 3.5–90 s into a run, but runs lasted about 0.1 s, so 0 of 6,500 logs recorded an injection.
   - The "UFO/Claude/OmniParser" baselines were scripted stand-ins with hard-coded outcomes.
   - Four metrics were mis-implemented. For example, RR treated "chaos enabled" as "chaos experienced".

   v2 changed five things:
   - injections are persisted with timestamps;
   - exposure-aware definitions;
   - step-triggered injection;
   - fixtures renamed and clearly separated from real agents;
   - every pre-v2 session is blocked from aggregation by a metrics version number.

8. **How would you compare a screenshot agent fairly with an accessibility-tree agent?**
   Hold the model, effort, step budget, tasks, seeds and VM snapshot fixed, and vary only the observation and action space (`claude_cua` vs `claude_a11y`). Compare per-task results with paired Wilcoxon tests and Holm correction, and report bootstrap CIs, exposure and $n$. The plan is pre-registered in `docs/EXPERIMENT_PLAN.md`.

9. **How do you make sure the chaos itself doesn't damage the system?**
   Modules make no registry, file or privilege changes. They only create windows they own (titled `[DAB]`), toggle repaint, or move the target window and restore it. Each module passes a safety check before loading, and cleanup runs unconditionally, even after agent errors. The fake consent prompt never triggers real elevation. Some *tasks* (not the chaos) change per-user settings, which is why real-agent runs belong in a VM.

10. **What evidence shows this benchmark produces meaningful results?**
    For the infrastructure, there is evidence: 171 unit tests and 880 controlled runs (paper §6). Timed-mode exposure ranged from 0% to 100% depending only on the calibration agent's pace, and a simple duration model predicted it within the 95% interval in all seven timed conditions. Step-triggered mode exposed every run at every pace, with the disruption landing 0.30–0.32 s before the next action. The sweep also exposed a pop-up cleanup race, which is now fixed and tested. For the scientific claim, not yet. Real-agent runs are pending, and the experiment plan defines in advance what would count as validating each metric. Until those runs exist, the honest claim is "a validated harness, not yet a validated benchmark".

11. **Why build a separate benchmark instead of extending OSWorld or Windows Agent Arena?**
    Their harnesses assume a quiet VM and check the final state; neither injects disruption *during* the run or records when it happened. Disruption has to sit inside the agent loop (step-triggered injection), and every metric must be conditioned on exposure, so the core had to be built around that. The task format and agent interface are deliberately close to theirs, so porting tasks or agents either way is straightforward. Porting chaos modules into Windows Agent Arena would be a good follow-up.

12. **How did you decide the seven chaos modules are realistic?**
    They are the interruptions a Windows user meets daily: dialogs, focus theft, lag, moved windows, consent prompts, toasts, missing scrollbars. Each one stays reversible, so the benchmark can't harm the machine. That is a design argument, not evidence. Whether they *predict* real-world failures is untested, and network loss, application crashes and misleading pop-up content are not covered yet (paper §10).

13. **Why this many tasks? Do they represent real workflows?**
    52 is a minimum, not a target. Each task needs a reliable, automatic success check from OS state, and that limits which tasks can be written quickly. The corpus mixes easy single-step tasks with multi-step and multi-app workflows (18 easy, 26 medium, 8 hard). It is weakest on long-horizon work and on applications like Office, so per-category claims for small categories aren't supported.

14. **What happens if an agent crashes or hangs halfway?**
    Each step is wrapped. An exception is logged as an `error` step, and three in a row is classed as unrecoverable (`error_streak`). The step budget and task timeout bound every run. Chaos cleanup and the `[DAB]` window sweep run in teardown whatever happened, and the next run starts from re-seeded inputs. If the *harness* itself crashes, the next session sweeps leftover chaos windows first. A VM checkpoint restore is the full answer.

15. **How do you stop agents overfitting the public tasks?**
    Not yet, and I say so: all 52 tasks are public and the held-out split is only planned (paper §3.2). Until it exists, results should be read as dev-set results.

16. **What is the biggest limitation compared with existing frameworks?**
    No real-agent results yet, and a much smaller corpus than OSWorld or Windows Agent Arena. Its contribution is the exposure-aware chaos methodology, not coverage.

## Note on outdated reviews

Some automated reviews describe the repository as having 30 tasks, six baselines including "UFO", "Claude" and "OmniParser", 7,280 runs, and a best TSR of 0.6464. That describes the **withdrawn v1** state, probably from a cached copy. The numbers are withdrawn, and the named baselines were scripted stand-ins (`docs/V1_RESULTS_WITHDRAWN.md`). Don't repeat them when presenting the project.
