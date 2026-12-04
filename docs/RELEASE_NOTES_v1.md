# DesktopAgentBench v1.0 Release Notes

> ⚠️ **The evaluation results in this release are withdrawn** (2026-12-04). The harness, tasks and chaos modules remain valid. See [V1_RESULTS_WITHDRAWN.md](V1_RESULTS_WITHDRAWN.md).

We are excited to announce the release of **DesktopAgentBench v1.0**, a robust, agent-agnostic benchmark framework for Windows desktop automation agents. 

This release includes the complete evaluation matrix comparing six baseline agents under various safe chaos injection conditions.

---

## Benchmark Scope & Methodology

DesktopAgentBench v1.0 evaluates agents on a structured matrix designed to stress-test their reliability:

- **Task Corpus**: 30 canonical tasks across 8 core Windows categories:
  - `calculator`, `text_editor`, `file_manager`, `graphics`, `browser`, `multi_app`, `settings`, `task_manager`
- **Chaos Injection**: 10 disruption profiles (Clean, Delay, Focus Steal, Moderate Combined, Notification, Popup, Resize, Scroll Hide, Severe Combined, UAC).
- **Baselines Tested**: 6 baseline agent configurations:
  - **No-op**: A control baseline executing no actions.
  - **Random**: A control baseline performing random mouse and keyboard interactions.
  - **Rule Agent**: A task-specialized calculator baseline.
  - **"claude", "omniparser", "ufo" adapters**: scripted fixtures named after those systems' interaction styles. Their outcomes were hard-coded and they did not run the real systems (see below).
- **Evaluation Runs**: ~~7,280 runs~~ — withdrawn; see below.

---

## Key Metrics Summary — withdrawn

The v1.0 metric figures previously listed here (TSR, RS, RR and LHDI for the six baselines) are **withdrawn**, along with the claims made from them. See [V1_RESULTS_WITHDRAWN.md](V1_RESULTS_WITHDRAWN.md). In brief:
- "Claude Computer Use", "OmniParser" and "UFO" were **scripted adapters with hard-coded outcomes**, not integrations of those systems.
- No chaos event reached any v1 run.
- RR, UAR, HAR, LHDI and RS were mis-implemented. They are fixed in metrics v2.

---

## How to Get Started

To run the v1.0 benchmark and evaluate your own agent:
1. Follow the setup instructions in [CONTRIBUTING.md](../CONTRIBUTING.md).
2. Configure your agent configuration inside `src/agents/`.
3. Launch the evaluator:
   ```bash
   python bench.py run --tasks-dir tasks/dev --agent <your_agent>
   ```
4. Generate evaluation reports using:
   ```bash
   python aggregate_results.py
   ```
