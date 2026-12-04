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
- Integrated two reference agents on the Claude API, one working from screenshots and one from the accessibility tree, plus JSONL event logging and an offline audit tool for reproducibility. The suite has 145 unit tests.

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
| "Fully deterministic experiments" | "Seeds are configurable and logged." Chaos seeds default to random, and real agents are not deterministic. |
| "Evaluator compares agent actions to expected outcomes" | "Evaluator checks the final OS state against task success criteria." |
| "VM-isolated runs" | "Includes a Hyper-V isolation script (not yet tested end to end)." |

## Likely interview questions

- **"What did you find?"** The main finding so far is methodological. In my pilot, chaos was scheduled on a wall clock while agents finished in about 0.1 s, so 0 of 6,500 logged runs recorded an injection, yet the metrics still showed differences between agents. That's why every chaos result now carries an exposure rate and why I added step-triggered injection. Real-agent results are the next step.
- **"Why not just use OSWorld or Windows Agent Arena?"** They measure whether an agent can finish a task on a quiet desktop. This measures whether it still finishes, without side effects, when the desktop misbehaves. The two are complementary.
- **"How do you stop an agent from gaming the success checks?"** It's a known limitation. Some checks, like a clipboard value or a file's existence, can be met from a shell. Agents under test must not get shell access, and checks should be strengthened with process or UI Automation evidence.
- **"Is the chaos safe?"** Modules make no registry, file or privilege changes. Every window they create is titled `[DAB]` and destroyed in cleanup. The fake consent prompt never triggers real elevation.
