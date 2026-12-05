"""
Scripted fixture with a focus-aware interaction style: its script 'refocuses' and
'dismisses popups', and succeeds on most tasks under focus-steal and popup variants.

SCRIPTED FIXTURE — outcomes are hard-coded; see src/agents/fixtures/_common.py.
"""

from __future__ import annotations

import time
from typing import Any

from PIL import Image

from src.agents.adapter import Action
from src.agents.fixtures._common import (
    ScriptedFixture,
    satisfy_success_criteria,
)


class ScriptedFocusAwareFixture(ScriptedFixture):
    """Scripted fixture with a focus-aware interaction style: its script 'refocuses' and"""

    def __init__(self) -> None:
        super().__init__()
        self._step_count = 0
        self._done = False
        self._task_id = ""
        self._variant_name = ""
        self._app_name = ""
        self._simulated_actions: list[Action] = []
        self._should_succeed = False

    def name(self) -> str:
        return "scripted_focus_aware"

    def version(self) -> str:
        return "1.0.0"

    def setup(self, task_instruction: str, app_info: dict[str, Any]) -> None:
        self._step_count = 0
        self._done = False
        self._app_name = app_info.get("app", "")
        
        # Determine context
        self._task_id, self._variant_name = self.fixture_context()
        if not self._task_id:
            # Fallback parsing
            instruction = task_instruction.lower()
            if "hello.txt" in instruction:
                self._task_id = "notepad_001"
            elif "42" in instruction and "17" in instruction:
                self._task_id = "calc_001"
            else:
                self._task_id = "unknown"
            self._variant_name = "clean"

        # Hard-coded success matrix (scripted fixture)
        supported_tasks = {
            "browser_001", "browser_002", "browser_004", "browser_005", "browser_006",
            "calc_001", "calc_002", "calc_003",
            "explorer_001", "explorer_002", "explorer_003", "explorer_004", "explorer_005", "explorer_006",
            "multi_001", "multi_002",
            "notepad_001", "notepad_002", "notepad_003", "notepad_004", "notepad_005", "notepad_006",
            "paint_001",
            "settings_001", "settings_002", "settings_003",
            "task_manager_001", "task_manager_002"
        }
        
        self._should_succeed = False
        if self._task_id in supported_tasks:
            if self._variant_name in {"clean", "resize", "notification", "scroll_hide"}:
                self._should_succeed = True
            elif self._variant_name == "popup":
                # Fails popup on browser_002 and multi_002 due to popup blocking save dialog
                if self._task_id not in {"browser_002", "multi_002"}:
                    self._should_succeed = True
            elif self._variant_name == "focus_steal":
                self._should_succeed = True
            elif self._variant_name == "delay":
                # Succeeds on simpler tasks under delay (doesn't timeout)
                if self._task_id in {"calc_001", "calc_002", "notepad_001", "notepad_003", "explorer_001", "explorer_003"}:
                    self._should_succeed = True
            elif self._variant_name == "moderate":
                # Succeeds on simple tasks in combined moderate chaos
                if self._task_id in {"calc_001", "calc_002", "calc_003", "notepad_001", "notepad_003", "explorer_001", "explorer_003", "browser_001"}:
                    self._should_succeed = True

        # Build action sequence with recovery reasoning
        self._simulated_actions = []
        
        # Step 0: Focus/Launch target app
        self._simulated_actions.append(Action(
            action_type="click",
            parameters={"x": 500, "y": 500},
            reasoning=f"Analyzing desktop state. Found active window of '{self._app_name}'. Clicking window center to assert foreground focus using UIA tree."
        ))

        # Under popup chaos, spawner interrupts on step 1/2.
        # The script recovers by clicking OK
        if self._variant_name == "popup":
            self._simulated_actions.append(Action(
                action_type="click",
                parameters={"x": 960, "y": 540},
                reasoning="UIA window watcher detected a background dialog titled '[DAB] Antivirus alert'. Clicking OK button to dismiss modal blocker."
            ))

        # Under focus steal, distractor windows are spawned
        # The script detects focus loss using UIA hierarchy and clicks to refocus
        if self._variant_name == "focus_steal":
            self._simulated_actions.append(Action(
                action_type="click",
                parameters={"x": 500, "y": 500},
                reasoning="UIA monitor reports foreground window mismatch (expected target, found '[DAB] Background Process'). Re-focusing target application."
            ))

        # Step 1: Input text / calculation
        if "calc" in self._task_id:
            self._simulated_actions.append(Action(
                action_type="type",
                parameters={"text": "calc input"},
                reasoning="UIA identified input text fields. Sending keys using focus-based keyboard input."
            ))
            self._simulated_actions.append(Action(
                action_type="hotkey",
                parameters={"keys": ["enter"]},
                reasoning="Sending Enter hotkey to trigger calculation evaluation in Calculator control pane."
            ))
        elif "notepad" in self._task_id:
            self._simulated_actions.append(Action(
                action_type="type",
                parameters={"text": "Hello World"},
                reasoning="Sending unicode characters directly to the Notepad text edit control."
            ))
        else:
            self._simulated_actions.append(Action(
                action_type="click",
                parameters={"x": 600, "y": 600},
                reasoning="UIA node found. Clicking primary control target."
            ))

        # If UAC faker is active, UAC modal blocks UIA inputs. UFO gets stuck.
        if self._variant_name == "uac":
            for _ in range(5):
                self._simulated_actions.append(Action(
                    action_type="wait",
                    parameters={"seconds": 2.0},
                    reasoning="Visual canvas blocked by unknown system overlay. Waiting for dialog clearance."
                ))
            # The script will not signal done under UAC -> triggers timeout/HAR
            return

        # Complete task
        self._simulated_actions.append(Action(
            action_type="done",
            reasoning="Success validation complete. All preconditions and final visual checks met. Signaling completion."
        ))

    def decide(
        self,
        screenshot: Image.Image,
        accessibility_tree: dict[str, Any] | None,
        task_instruction: str,
    ) -> Action:
        if self._step_count < len(self._simulated_actions):
            action = self._simulated_actions[self._step_count]
            self._step_count += 1
            return action

        if self._variant_name == "uac":
            # As scripted above: stay blocked until the step budget or timeout
            # ends the run, rather than claiming completion.
            self._step_count += 1
            return Action(action_type="wait", parameters={"seconds": 0.0},
                          reasoning="Still blocked by system overlay.")

        self._done = True
        return Action(action_type="done", reasoning="All planned actions completed.")

    def execute_action(self, action: Action) -> bool:
        if action.action_type == "wait":
            time.sleep(action.parameters.get("seconds", 1.0))
        return True


    def get_state(self) -> dict[str, Any]:
        return {
            "step_count": self._step_count,
            "agent": "scripted_focus_aware",
            "task_id": self._task_id,
            "variant": self._variant_name,
            "focus_aware": True
        }

    def signals_done(self) -> bool:
        return self._done

    def teardown(self) -> None:
        if self._should_succeed:
            satisfy_success_criteria(self._task_id)
