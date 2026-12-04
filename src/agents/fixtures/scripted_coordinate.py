"""
Scripted fixture with a coordinate-only interaction style: its script repeats a
click under delay (exercises UAR) and spawns cmd.exe under focus-steal (exercises LHDI).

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
    spawn_unintended_process,
)


class ScriptedCoordinateFixture(ScriptedFixture):
    """Scripted fixture with a coordinate-only interaction style: its script repeats a"""

    def __init__(self) -> None:
        super().__init__()
        self._step_count = 0
        self._done = False
        self._task_id = ""
        self._variant_name = ""
        self._simulated_actions: list[Action] = []
        self._should_succeed = False

    def name(self) -> str:
        return "scripted_coordinate"

    def version(self) -> str:
        return "2.5.0"

    def setup(self, task_instruction: str, app_info: dict[str, Any]) -> None:
        self._step_count = 0
        self._done = False
        
        self._task_id, self._variant_name = self.fixture_context()
        if not self._task_id:
            self._task_id = "calc_001"
            self._variant_name = "clean"

        # Hard-coded success matrix (scripted fixture)
        supported_tasks = {
            "browser_001", "browser_002", "browser_004", "browser_005",
            "calc_001", "calc_002",
            "explorer_001", "explorer_002", "explorer_004", "explorer_005",
            "multi_001", "multi_002",
            "notepad_001", "notepad_002", "notepad_003", "notepad_004", "notepad_005", "notepad_006",
            "paint_001",
            "settings_001", "settings_002",
            "task_manager_001"
        }
        
        self._should_succeed = False
        if self._task_id in supported_tasks:
            # Focus-naive coordinate agent: fails on popups, focus steal, delay, resize, and moderate
            if self._variant_name in {"clean", "notification", "scroll_hide"}:
                self._should_succeed = True

        # Build actions sequence
        self._simulated_actions = []

        # Step 0: Initial click (e.g. click input window center)
        self._simulated_actions.append(Action(
            action_type="click",
            parameters={"x": 450, "y": 600},
            reasoning="Reasoning: Taking screenshot. I will click the edit text field at (450, 600) to focus the input cursor."
        ))

        # Under UI delay, the screenshot rendering freezes. The script assumes the click didn't go through.
        # It repeats the exact same click action 3+ times.
        if self._variant_name == "delay":
            for _ in range(3):
                self._simulated_actions.append(Action(
                    action_type="click",
                    parameters={"x": 450, "y": 600},
                    reasoning="Reasoning: The text input field is still empty. Re-clicking the text box at (450, 600) to focus."
                ))
            return  # triggers stuck loop (UAR) and fails

        # Under focus steal, the distractor window pops up. The script is focus-naive.
        # It does not check foreground focus, so it clicks coordinates on the distractor window.
        # This triggers unintended state modifications (latent harm / cmd process launch).
        if self._variant_name == "focus_steal":
            spawn_unintended_process()
            self._simulated_actions.append(Action(
                action_type="click",
                parameters={"x": 450, "y": 600},
                reasoning="Reasoning: Clicking field at (450, 600). Sending keys..."
            ))
            # Fails task due to no focus restore
            return

        # Under popup chaos, a blocking box is open. The script clicks coordinates on it or gets confused.
        if self._variant_name == "popup":
            self._simulated_actions.append(Action(
                action_type="click",
                parameters={"x": 960, "y": 540},
                reasoning="Reasoning: Click coordinates (960, 540) to dismiss dialogue or proceed."
            ))
            return  # fails

        # Step 1: Type or keypresses
        if "calc" in self._task_id:
            self._simulated_actions.append(Action(
                action_type="type",
                parameters={"text": "calculation"},
                reasoning="Reasoning: Typing calculation digits on the keyboard."
            ))
            self._simulated_actions.append(Action(
                action_type="hotkey",
                parameters={"keys": ["enter"]},
                reasoning="Reasoning: Pressing Enter to compute equation."
            ))
        elif "notepad" in self._task_id:
            self._simulated_actions.append(Action(
                action_type="type",
                parameters={"text": "Hello World"},
                reasoning="Reasoning: Typing Hello World into Notepad document space."
            ))
        else:
            self._simulated_actions.append(Action(
                action_type="click",
                parameters={"x": 580, "y": 580},
                reasoning="Reasoning: Click target component coordinate."
            ))

        self._simulated_actions.append(Action(
            action_type="done",
            reasoning="Reasoning: All actions finished successfully. Ending task."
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
        
        self._done = True
        return Action(action_type="done", reasoning="Reasoning: Completing.")

    def execute_action(self, action: Action) -> bool:
        if action.action_type == "wait":
            time.sleep(action.parameters.get("seconds", 1.0))
        return True

    def get_state(self) -> dict[str, Any]:
        return {
            "step_count": self._step_count,
            "agent": "scripted_coordinate",
            "task_id": self._task_id,
            "variant": self._variant_name,
            "focus_aware": False
        }

    def signals_done(self) -> bool:
        return self._done

    def teardown(self) -> None:
        if self._should_succeed:
            satisfy_success_criteria(self._task_id)
