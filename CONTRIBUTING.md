# Contributing to DesktopAgentBench

Welcome! We appreciate your interest in contributing to DesktopAgentBench. This document provides step-by-step guidelines for setting up the environment, writing unit tests, and adding new tasks, agents, and chaos modules to the benchmark.

---

## 1. Development Setup & Running Tests

DesktopAgentBench is designed to run on **Windows** environments, but code development and unit testing can also be performed with Win32 API mocks in headless CI environments.

### Environment Setup
1. Clone the repository and navigate to the project directory:
   ```bash
   git clone https://github.com/Raghava00001/DesktopAgentBench.git
   cd DesktopAgentBench
   ```
2. Create and activate a Python virtual environment:
   ```bash
   python -m venv .venv
   .venv\Scripts\activate
   ```
3. Install the package with development dependencies (add `agents` for the Claude reference agents):
   ```bash
   pip install --upgrade pip
   pip install -e ".[dev]"
   ```

### Running Verification & Tests
Before making a pull request, run the same checks as CI: lint, corpus validation and unit tests.
- **Lint**:
  ```bash
  python -m ruff check .
  ```
- **Corpus Validation**:
  ```bash
  python bench.py validate
  ```
- **Run Unit Tests**:
  ```bash
  python -m pytest
  ```

---

## 2. How to Add a New Task

Benchmark tasks are defined as JSON files grouped by category under the `tasks/dev/` directory.

### Steps to Add a Task:
1. Identify the application category (e.g., `text_editor`, `browser`, `calculator`).
2. Create a new JSON file under `tasks/dev/{category}/` named `{app}_{id}.json` (e.g., `notepad_004.json`).
3. Fill out the task schema. Refer to [TASK_AUTHORING.md](docs/TASK_AUTHORING.md) for a detailed reference on preconditions, success criteria, and schema types.
4. Validate the task definition file:
   ```bash
   python bench.py validate
   ```

---

## 3. How to Add a New Agent

Agents implement the `AgentAdapter` interface in `src/agents/adapter.py`. The harness gives an agent only what `decide()` receives (screenshot, optional accessibility tree, instruction); it never exposes chaos state.

### Steps to Add an Agent:
1. Subclass `AgentAdapter` and implement its abstract methods:
   ```python
   from src.agents.adapter import Action, AgentAdapter

   class MyAgent(AgentAdapter):
       def name(self) -> str:
           return "my_agent"

       def setup(self, task_instruction, app_info) -> None: ...
       def decide(self, screenshot, accessibility_tree, task_instruction) -> Action: ...
       def execute_action(self, action: Action) -> bool: ...
       def signals_done(self) -> bool: ...
       def teardown(self) -> None: ...
   ```
2. Run it without registering it, as `module.path:ClassName`:
   ```bash
   python bench.py run --agent my_package.my_agent:MyAgent --chaos-trigger step
   ```
   or add it to `_BUILTIN_AGENTS` in `src/agents/registry.py`, or expose it through the `desktopagentbench.agents` entry-point group.
3. Document any API keys or runtime configuration it needs.
4. The full interface and action types are in [AGENT_INTEGRATION.md](docs/AGENT_INTEGRATION.md).

---

## 4. How to Add a New Chaos Module

Chaos modules implement `ChaosModule` in `src/chaos/interface.py` and must follow the safety contract (Appendix A of the paper, and [CHAOS_MODULES.md](docs/CHAOS_MODULES.md)).

### Steps to Add a Chaos Module:
1. Create `src/chaos/modules/my_disruption.py`:
   ```python
   from src.chaos.injector import ChaosEvent
   from src.chaos.interface import ChaosContext, ChaosModule

   class MyDisruption(ChaosModule):
       def name(self) -> str:
           return "my_disruption"

       def inject(self, context: ChaosContext) -> ChaosEvent: ...
       def cleanup(self) -> None: ...   # idempotent; undoes everything inject did
       def is_safe(self) -> bool:
           return True
   ```
2. Follow the contract:
   - title every window you create `[DAB] ...` so the cleanup watchdog can find it;
   - create, pump and destroy each window on one thread you own (a Win32 window belongs to the thread that created it);
   - draw every random choice from `self._rng`, which the injector seeds per run;
   - make no registry, file-system or privilege changes.
3. Register it in `src/chaos/registry.py` (built-ins) or through the `desktopagentbench.chaos` entry-point group, and add it to the profile schema in `src/core/config.py` so profiles can enable it.
4. Document it in [CHAOS_MODULES.md](docs/CHAOS_MODULES.md) and add tests in `tests/test_chaos_modules.py`.
