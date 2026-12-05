# DesktopAgentBench — Project Review (Pros & Cons)

*Reviewed: 2026-12-04 · Scope: full repo (`src/`, `tasks/`, `configs/`, `tests/`, `results/`), `docs/research_paper.md`, `desktopagentbench.pdf`*

---

## 1. What the project is

DesktopAgentBench is a Windows-only harness that runs a desktop agent on a task (e.g. "compute 42 × 17 in Calculator and copy it"). While the agent works, it injects safe, reversible disruptions ("chaos"): popups, focus stealing, UI freezes, window resizes, fake UAC prompts, toasts, and hidden scrollbars. It then checks the real OS state (clipboard, files, registry, processes) to decide success. From those checks it computes 7 metrics.

| Part | Where | Size |
|---|---|---|
| CLI + orchestrator loop | `bench.py`, `src/core/orchestrator.py` | setup → chaos → agent loop → teardown → evaluate |
| Chaos engine (7 modules, 4+ profiles) | `src/chaos/` | Win32 `MessageBoxTimeoutW`, `SetForegroundWindow`, `WM_SETREDRAW`, `MoveWindow`, … |
| Agent interface + 6 built-ins | `src/agents/` | `AgentAdapter` ABC; noop, random, rule, "ufo", "claude", "omniparser" |
| Evaluator (state-based checks) | `src/core/evaluator.py` | file / clipboard / registry / process / window checks |
| Metrics + stats + reports | `src/metrics/` | TSR, RS, RR, UAR, HAR, LHDI, ITS with CIs |
| Task corpus | `tasks/dev/` | 30 JSON tasks, 8 categories |
| Tests / CI | `tests/`, `.github/workflows/ci.yml` | 87 tests, **all pass** (checked locally, 7.6 s) |

---

## 2. Pros

### Research idea
- **A real, under-studied gap.** OSWorld and WindowsAgentArena test agents on a clean desktop. Real desktops have toasts, focus theft, update dialogs and lag. Measuring *resilience* rather than only capability is a strong, publishable angle.
- **Disruptions happen while the agent runs.** Chaos is injected during the live loop, not as a static visual change. This sets it apart from GUI-Robust-style work.
- **Safety is designed in.** Chaos windows are owned by the benchmark and tagged `[DAB]`. Modules implement `cleanup()`, and events are logged with timestamps. A fake UAC prompt instead of a real elevation is the right call.
- **The metrics go beyond success rate.** RS (degradation vs. clean), RR (recovery), and LHDI (side effects even on success) are the right *kinds* of questions to ask about agents in production.

### Engineering
- **Clean, modular architecture.** The adapter ABC, chaos registry, scheduler, profiles, evaluator and metrics are separate. The structure is easy to extend, and `docs/AGENT_INTEGRATION.md` and `docs/CHAOS_MODULES.md` explain how.
- **Declarative task schema.** Tasks are JSON with preconditions, success criteria, partial credit, chaos compatibility, step and time limits. Adding tasks needs no code (`docs/TASK_AUTHORING.md`).
- **Ground-truth evaluation from OS state.** Success is judged from clipboard, files, registry and processes, not from the agent's own claim. This is the correct design for a benchmark.
- **Reproducibility plumbing.** It has seeds, JSONL step logs, screenshots, per-session `metrics.json`, and a variant generator.
- **Good project hygiene.** It has `pyproject.toml`, CI on `windows-latest`, issue templates, CONTRIBUTING, a leaderboard and release notes. Tests pass.
- **Honest negative results in the paper.** H1 and H3 are reported as *not supported* instead of being quietly dropped.

---

## 3. Cons

Ordered by severity. **#1 matters far more than all the others.** Please read it before submitting the paper anywhere.

### 🔴 Critical: the headline results are hard-coded, not measured

The "UFO", "Claude" and "OmniParser" agents are not agents. Each adapter (`src/agents/builtin/ufo_agent.py`, `claude_agent.py`, `omniparser_agent.py`) does the following:

1. **Reads the answer key from the harness.** `_get_context()` walks the Python call stack with `inspect.stack()` until it finds the orchestrator's `_execute_single_run`. It then reads the current `task_id` and **chaos variant name** out of its local variables (`ufo_agent.py:21-31`).
2. **Picks its outcome from a hard-coded table.** `supported_tasks` combined with `if variant in {"clean","resize","notification","scroll_hide"}: should_succeed = True` (`ufo_agent.py:182-210`). Claude gets a smaller table (`claude_agent.py:179-194`).
3. **Does not act on the desktop.** `decide()` ignores the screenshot and replays a scripted list. `execute_action()` only sleeps on `wait` and returns `True` for every click and keystroke (`ufo_agent.py:296-299`). No mouse or keyboard input ever happens.
4. **Writes the success artifacts directly in `teardown()`.** `satisfy_success_criteria(task_id)` puts "714" on the clipboard, writes `hello.txt`, sets registry values, and so on (`ufo_agent.py:82-142`, `315-316`). The evaluator then "verifies" files the adapter wrote itself.
5. **Creates the "latent harm" itself.** Under `focus_steal`, the Claude adapter calls `spawn_unintended_process()`, which literally launches `cmd.exe` (`claude_agent.py:144-149`, `220-221`).

**What this means for the paper:**
- Every number in Tables 1–3 for UFO, Claude and OmniParser follows from these lookup tables and the evaluator, not from agent behaviour. For example, UFO focus-steal = 0.90 and Claude focus-steal = 0.00 because the code says so.
- **H2 ("focus-aware agents recover better") is circular.** The "focus-aware" agent was written to succeed under focus steal, and the "focus-naive" one was written to fail.
- **The H3 "mechanism of latent harm"** (§7.1, *"rapid, sequential clicks… execute coherently in background applications… opening administrative menus, editing inactive system files"*) describes events that never happen. No clicks are sent. Claude's extra LHDI comes from the adapter spawning `cmd.exe`.
- **The scroll_hide explanation** (*"the subset of tasks they complete do not require scrolling"*) is a post-hoc story for a value fixed by the `{"clean","notification","scroll_hide"}` set.
- **The abstract says "we find…" and "our results confirm…".** The only disclosure is one bullet in §7.3: *"behavioral simulations designed to model their interface control styles."* That bullet does not say that outcomes are predetermined, that the adapters read the harness state, or that they write the success artifacts themselves. A reviewer who opens the code will likely treat this as fabricated results. Using real product names ("Claude Computer Use", "Microsoft UFO", "OmniParser") for scripted stand-ins makes it worse, because readers will assume those systems were evaluated.
- **The run count adds no information.** "7,280 runs" sounds substantial, but each scripted agent behaves identically on every repetition. The 5 repetitions per cell only make the confidence intervals look tighter.

**How to fix it (any one is defensible):**
- **(a) Best:** integrate at least one real agent, such as a real Claude computer-use loop, the real UFO, or an open VLM with OmniParser. Rerun the matrix, even at small n (for example 30 tasks × 10 variants × 3 reps).
- **(b) Reframe the paper as a harness/systems paper.** Present the six built-ins as *harness validation fixtures* that prove the metrics and the chaos pipeline respond as designed. Rename them (e.g. `scripted_focus_aware`, `scripted_coordinate_naive`), remove the empirical claims about real products, and state plainly in the abstract and methods that their outcomes are scripted.
- In either case, remove the stack-inspection and `satisfy_success_criteria` paths from anything labelled as an agent. An adapter should only see what `decide()` receives.

### 🟠 High: two of the seven metrics never fire, and two others are weak

- **UAR and HAR are 0.0000 for every agent**, including the cases the code comments say should trigger them:
  - Claude under `delay` makes 4 identical clicks and should hit the stuck-loop rule. But `decide()` then returns `done`, so the last three recorded steps are `click, click, done` and `_detect_unrecoverable` (`evaluator.py:268-294`) never matches.
  - UFO under `uac` is commented "will not signal done → triggers timeout/HAR". In fact it falls through to `done` after the waits.
  - A metric that cannot vary is not evidence. Either fix the detection or drop UAR and HAR from the tables.
- **RR does not measure recovery.** `_detect_disruption` returns True if *any* chaos module was **configured/active** during any step (`evaluator.py:249-253`). It does not check whether a disruption actually hit the agent's action. `_detect_recovery` is just `disrupted and success`. So RR ≈ TSR on chaos runs, which is not "recovered after a chaos event actively intersected its action sequence" (paper §4.3).
- **LHDI measures background noise.** `noop` does nothing, yet it has the **highest** LHDI (0.1169). `rule` has the lowest. Side effects come from a global file and process diff (`evaluator.py:396-447`), so chaos modules' own helpers (e.g. PowerShell for toasts), OS background processes and leftovers get counted against the agent. The noop result alone undermines any LHDI comparison in §7.1.
- **RS can exceed 1 and has no CI.** Rule's RS = 1.1455 because its clean TSR (0.0833) is *lower* than its chaos TSR. That is a small-sample and denominator artifact, and the paper presents it without comment.
- **Profiles run on different task subsets.** `chaos_compatibility` filters tasks per variant. That is why TSR values like 6/7 = 0.8571 appear. Columns in Table 2 therefore use different denominators and are not directly comparable. The paper never says this.
- **ITS mixes units.** It divides steps by wall-clock time by `max_steps`. Scripted agents with `wait` sleeps dominate it (random ITS 2.59 > Claude 2.16), so it says little about efficiency.

### 🟠 High: the paper text does not match the code in several places
- §5 says UFO "uses its window watcher threads to refocus… and dismiss overlapping modals". No such threads exist. The click at (960, 540) is never executed.
- The safety claim in README and §3.2 says *"no registry changes"*. That holds for chaos, but the built-in adapters write HKCU theme and taskbar keys and launch `cmd.exe` and `taskmgr.exe` on the host. Anyone running the benchmark will have their theme changed.
- Possibly unverifiable references: "AgentHijack (2026), arXiv:2605.25707" and the GUI-Robust entry have no authors. Check every citation against arXiv before submission.
- `docs/paper_draft.md` and `docs/research_paper.md` both exist and can drift apart. Keep only one source of truth.

### 🟡 Medium: scope and validity
- **Small corpus.** 30 tasks, with 2–3 tasks in several categories, so per-category TSRs rest on very few tasks. The README's `tasks/held_out/` split is not in the repo, which is fine if it is private, but the paper never uses it.
- **Some success criteria are easy to game.** Clipboard equals "714", or a file exists with certain text. A real agent could pass by writing the file directly (e.g. via a shell) instead of using the GUI. Consider requiring process or UIA evidence, or blocking shell access.
- **One machine, one resolution (1920×1080), sequential runs, and no isolation from the user's own desktop session.** There is no VM or snapshot reset between runs, so state can leak across runs. That probably contributes to the LHDI noise.
- **The accessibility tree is never passed to agents.** `a11y_tree = None  # TODO` (`orchestrator.py:309`). A UIA-based agent like UFO cannot be evaluated fairly until this is wired up.
- **Chaos timing is random relative to agent steps.** Whether a popup lands mid-action is luck, and a scripted agent finishing in ~1 s may never meet it. Event-triggered chaos ("fire when the agent is about to type") would make disruption exposure controllable.

### 🟢 Low: code and presentation
- `satisfy_success_criteria` and its helpers are copy-pasted across three adapters. All exceptions are swallowed with `except Exception: pass`.
- `Any` is used in annotations without being imported in the adapters. It only works because of `from __future__ import annotations`.
- PDF formatting: bullet lists collapse into inline `*` text (§3.1, §3.2), the architecture figure is ASCII art, and there are no plots, author names or affiliations.
- Committed results mix runs of different sizes (135-run and 1400-run sessions, rule at 280). The paper should state which sessions produced each table. `aggregate_results.py` should pin them.

---

## 4. Verdict

| Dimension | Rating | Note |
|---|---|---|
| Problem / idea | ★★★★☆ | Timely and useful; resilience under live disruption is a real gap |
| Harness engineering | ★★★★☆ | Clean, modular, tested, documented |
| Chaos engine | ★★★★☆ | Safe, reversible, logged; timing could be smarter |
| Metric design (on paper) | ★★★☆☆ | Good ideas; 4 of 7 are mis-implemented or saturated |
| Empirical results | ★☆☆☆☆ | Scripted outcomes presented as findings about real systems |
| Paper as written | ★★☆☆☆ | Not submittable until the results section is fixed or reframed |

**Bottom line:** the *benchmark* is a solid, publishable contribution. The *experiments* are not experiments yet. Wire up one or two real agents (or reframe the paper as a harness paper with clearly labelled scripted fixtures), fix UAR, HAR, RR and LHDI so they can vary, and this becomes a credible workshop or benchmark-track paper.

---

## 5. Update (2026-12-04): what was fixed

### A new, critical finding: chaos never reached any agent
An audit of the retained run logs (`scripts/audit_sessions.py`) shows:
- **0 of 6,500 retained runs recorded a chaos injection.** The injector kept events in memory and never wrote them to `chaos_events.jsonl`.
- **Agents finished before chaos could start.** The first injection was drawn from `frequency_range`, so the earliest possible was 3.5 s (severe) and ≥ 8 s for every other variant. Median run length was 0.08–0.14 s. Only **45 of 5,720 chaos runs (0.8%)** lasted long enough to be hit at all.
- Every chaos-dependent number in v1 (per-variant TSR, RS, RR, UAR, HAR, LHDI) is therefore invalid. This finding now *motivates* the paper (§5 "Exposure Validity") instead of undermining it.

### Code fixes (109 tests pass, 22 of them new)
| Metric / component | Before | After | Where |
|---|---|---|---|
| Disruption / **RR** | "a module was configured" = disrupted; RR = 1.0 when nothing was disrupted | Disrupted only if a recorded injection **precedes an agent step**; RR is `n/a` with no exposure and always reports `n` | `src/core/evaluator.py` `_detect_disruption`; `src/metrics/calculator.py` `_compute_rr` |
| **UAR** | Only the last 3 steps checked (`done` always broke the loop); step budget ignored | Stuck loop **anywhere** (ignoring wait/done); step **or** time budget exhausted; error streaks | `_detect_unrecoverable`, `_has_stuck_loop`, `_has_error_streak` |
| **HAR** | `timed_out and not done` (never fired) | Explicit help action (`ask_human`, …) **or** budget exhausted with zero progress | `_detect_human_assistance` |
| **LHDI** | Every new system process counted; no file snapshot at all, so the no-op agent scored *worst* | File snapshot of Desktop and Documents; expected paths, parent folders and precondition moves allowed; OS background, chaos-helper and target-app processes filtered | `_detect_side_effects`; `ProcessManager.capture_state` |
| **RS** | Pooled ratio over mismatched task sets; 0.0 when undefined | Per-variant ratio on **matched tasks**, averaged; `n/a` when undefined; `per_variant_n` | `_compute_rs` |
| **TSR** | No denominators | `per_variant_n` for every cell | `_compute_tsr` |
| Chaos timing | First injection after 10–90 s | `first_injection_delay_range` (default 0.5–3 s) | `config.py`, `scheduler.py`, `injector.py` |
| Event logging | `chaos_events.jsonl` always empty | All events persisted with original timestamps | `orchestrator.py`, `recorder.py` |
| Fast agents | No pacing | `min_step_interval_seconds` config | `orchestrator.py`, `config.py` |
| Reports | NaN would crash formatting / emit invalid JSON | `n/a` in tables, `null` in JSON | `reporter.py`, `bench.py`, `aggregate_results.py` |
| Audit | none | `scripts/audit_sessions.py` (exposure, UAR, HAR, durations from logs) | new |

### Paper
`docs/research_paper.md` and `desktopagentbench.pdf` have been rewritten as **v2**:
- It is now an honest harness-and-methodology paper. The contribution is **exposure-aware evaluation**, and the pilot failure serves as the motivating case study.
- The scripted fixtures are described as harness-validation fixtures with predetermined outcomes. No claims are made about UFO, Claude or OmniParser.
- Metric definitions match the code exactly. There is a reporting checklist, a pre-registered analysis plan, and corrected reference titles and IDs, with unverifiable ones flagged **VERIFY**.
- *(Updated 2026-12-05)* The paper was restructured: §6 reports a measured exposure experiment, §7 harness verification, and §8 the pre-registered real-agent protocol. The real-agent results are still needed.

---

## 6. Roadmap: major and minor changes

### Major (must do before submitting anywhere)
1. 🟡 **Partly done (2026-12-04): agents built, not yet evaluated.** `claude_cua` (screenshot-only, computer-use toolset) and `claude_a11y` (UIA tree plus element tools) are implemented and unit-tested against a fake API. The orchestrator now passes the accessibility tree. *Remaining:* run them in a VM and add a results section (paper §8 protocol). Original item: **Evaluate at least one real agent, ideally two.** Use a screenshot-only computer-use loop (Claude or GPT computer-use API) and an accessibility-tree agent (UFO or Windows Agent Arena's Navi). Wire up the accessibility tree first (`orchestrator.py`: `a11y_tree = None  # TODO`). Without this the paper has no empirical result. Budget: 30 tasks × ~10 variants × 3 reps ≈ 900 runs per agent.
2. ✅ **Done (2026-12-04): v1 numbers withdrawn.** The canonical notice is `docs/V1_RESULTS_WITHDRAWN.md`. The README and leaderboard have been reset; the release notes, both reports and the old draft carry withdrawal banners; and the fixture docstrings now say "scripted fixture — not the named product". `metrics.json` now carries `metrics_version: 2`, and every aggregator (`aggregate_results.py`, `generate_release_package.py`, `bench.py report`) skips older sessions. The hard-coded hypothesis section was removed from `aggregate_results.py`. The product-name registry keys were removed by item 3.
3. ✅ **Done (2026-12-04):** the fixtures are now `scripted_focus_aware`/`scripted_coordinate`/`scripted_parser` in `src/agents/fixtures/`, with shared helpers and an explicit `set_fixture_context()` hook; the stack sniffing is gone. (`satisfy_success_criteria` is kept: the fixtures exist to exercise the metrics, not to act.) Original item: **Rename and isolate the scripted fixtures.** Rename `ufo`/`claude`/`omniparser` to e.g. `scripted_focus_aware`, `scripted_coordinate`, `scripted_parser` and move them to `src/agents/fixtures/`. Remove the `inspect.stack()` context sniffing. Ideally drop `satisfy_success_criteria` too: a fixture that "succeeds" should do so by acting, e.g. the rule agent's real keystrokes. Using product names for scripted stand-ins is the biggest reputational risk in the repo.
4. 🟡 **Partly done (2026-12-04):** `scripts/run_in_hyperv.ps1` restores a checkpoint, runs in the guest and copies results back. It is untested, and Windows Home has no Hyper-V. Original item: **Isolate runs.** Use a Hyper-V or VirtualBox snapshot restore between runs (the `EnvironmentConfig.use_vm` flag exists but is unused), or at least a dedicated Windows user profile. This makes LHDI meaningful and lets the no-op calibration pass.
5. ✅ **Done (2026-12-04):** `--chaos-trigger step` injects every enabled module at `trigger_steps` (default step 1), after the agent decides and before its action lands. A noop smoke run had exposure 2/2. Original item: **Event-triggered chaos.** Add a mode that fires a module *just before step k* (or on the agent's first `type`/`click`). Exposure then becomes guaranteed and controllable instead of probabilistic, which makes recovery comparisons much stronger.
6. ✅ **Done (2026-12-04):** task-clustered bootstrap CIs for TSR, RS, RR, UAR and HAR in `metrics.json`; `paired_wilcoxon`, `holm_correction` and `scripts/compare_agents.py`. Original item: **Statistics.** Add bootstrap CIs over tasks for RS and RR, and paired Wilcoxon tests with Holm correction between agents. `src/metrics/statistics.py` already has the primitives.

### Minor (quality and polish)
1. Stop `aggregate_results.py` hard-coding agent names and the three v1 hypotheses. Generate the hypothesis section from config, or drop it.
2. Strengthen gameable criteria: require process or UIA evidence (e.g. Notepad's title shows the saved file) alongside "file exists" or clipboard checks, and block shell tools for agents under test.
3. ✅ Done: 52 tasks; required input files are now seeded before every run (they were never created before, so in-place edit tasks could not pass). Original item: Grow the corpus to ≥ 50 tasks. Categories with only 2 tasks (Paint, Task Manager, multi-app) cannot support per-category claims.
4. Make the latent-harm process diff PID- and parent-aware. Name-based diffs miss a second `notepad.exe` and over-count renamed helpers.
5. ✅ Helpers deduplicated into `src/agents/fixtures/_common.py`. Original item: Deduplicate the copy-pasted helpers in the three fixture adapters and replace the silent `except Exception: pass`.
6. ✅ Root cause found and fixed: a combined profile named `clean` duplicated the clean baseline, and its runs overwrote the baseline's folders. Original item: `metrics.json` reports 1,400 runs per agent, but only 1,250 run folders exist. Find out whether run IDs collide (e.g. variants sharing a folder name) and fix it.
7. ✅ Done: `metrics.json` has an `environment` fingerprint, and per-run chaos seeds come from `base_seed` and are logged. *Remaining:* make `aggregate_results.py` cite session IDs. Original item: Record the Windows build, hardware, seeds and config hash in every session's `metrics.json`. Make `aggregate_results.py` cite session IDs in the report.
8. Keep one paper source. Delete or archive `docs/paper_draft.md`, and build the PDF in CI (`pandoc docs/research_paper.md -o desktopagentbench.pdf --pdf-engine=xelatex`).
9. Add a real figure (architecture diagram, plus an exposure/recovery chart once there are results) in place of the ASCII art.
10. Verify every reference against arXiv or the publisher, especially items 8, 9 and 12 in the v2 paper.

### Where to submit (after Major 1–3)
A benchmark track is the natural fit: **NeurIPS Datasets & Benchmarks**, or a workshop on agents, evaluation or computer-use. The exposure-validity lesson plus a two-agent study is a solid workshop paper. With a larger corpus and 3–4 real agents it becomes a credible D&B submission.
