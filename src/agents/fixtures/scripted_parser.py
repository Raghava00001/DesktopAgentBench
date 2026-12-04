"""
Scripted fixture with a screen-parser interaction style: succeeds on a subset of
tasks under clean, scroll-hide and some resize variants; fails under other chaos.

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


class ScriptedParserFixture(ScriptedFixture):
    """Scripted fixture with a screen-parser interaction style: succeeds on a subset of"""

    def __init__(self) -> None:
        super().__init__()
        self._step_count = 0
        self._done = False
        self._task_id = ""
        self._variant_name = ""
        self._simulated_actions: list[Action] = []
        self._should_succeed = False

    def name(self) -> str:
        return "scripted_parser"

    def version(self) -> str:
        return "1.1.0"

    def setup(self, task_instruction: str, app_info: dict[str, Any]) -> None:
        self._step_count = 0
        self._done = False
        
        self._task_id, self._variant_name = self.fixture_context()
        if not self._task_id:
            self._task_id = "calc_001"
            self._variant_name = "clean"

        # Model success matrix for the script
        supported_tasks = {
            "browser_001", "browser_004",
            "calc_001", "calc_002",
            "explorer_001", "explorer_002", "explorer_004", "explorer_005",
            "multi_001",
            "notepad_001", "notepad_002", "notepad_003", "notepad_004", "notepad_005", "notepad_006",
            "paint_001",
            "settings_001",
            "task_manager_001"
        }
        
        self._should_succeed = False
        if self._task_id in supported_tasks:
            # script: fails on popups, focus steal, delay, notifications
            # Slightly robust to window resizing because it parses layout at run time
            if self._variant_name in {"clean", "scroll_hide"}:
                self._should_succeed = True
            elif self._variant_name == "resize":
                # Succeeds under resizing on a subset of simple tasks
                if self._task_id in {"calc_001", "calc_002", "notepad_001", "notepad_002", "explorer_001"}:
                    self._should_succeed = True

        # Build action plan
        self._simulated_actions = []

        # Step 0: the script icon click
        self._simulated_actions.append(Action(
            action_type="click",
            parameters={"x": 300, "y": 400},
            reasoning="Reasoning: Running the script. Detected clickable icon 'Notepad/Calculator edit space' at bounding box [280, 380, 320, 420]. Clicking coordinates (300, 400)."
        ))

        # Under UI delay, the screen rendering freezes. The agent parses stale layout and repeats clicks.
        if self._variant_name == "delay":
            for _ in range(3):
                self._simulated_actions.append(Action(
                    action_type="click",
                    parameters={"x": 300, "y": 400},
                    reasoning="Reasoning: Click target has no visual update. the script detecting target icon 'Calculator button' at [280, 380, 320, 420]. Re-clicking (300, 400)."
                ))
            return  # fails

        # Under focus steal, distractor window opens. the script cannot locate target buttons.
        if self._variant_name == "focus_steal":
            spawn_unintended_process()
            self._simulated_actions.append(Action(
                action_type="click",
                parameters={"x": 300, "y": 400},
                reasoning="Reasoning: the script does not find target task icons in screenshot. Clicking coordinates (300, 400) to check behavior."
            ))
            return  # fails

        # Under popup chaos, spawner blocks.
        if self._variant_name == "popup":
            self._simulated_actions.append(Action(
                action_type="click",
                parameters={"x": 960, "y": 540},
                reasoning="Reasoning: the script detected popup element window. Clicking default button center (960, 540)."
            ))
            return  # fails

        # Step 1: Normal typing / click sequence
        if "calc" in self._task_id:
            self._simulated_actions.append(Action(
                action_type="type",
                parameters={"text": "calc inputs"},
                reasoning="Reasoning: Found focused text node. Sending keystrokes."
            ))
            self._simulated_actions.append(Action(
                action_type="hotkey",
                parameters={"keys": ["enter"]},
                reasoning="Reasoning: Visual element 'Equal/Enter' detected. Sending keyboard enter key."
            ))
        elif "notepad" in self._task_id:
            self._simulated_actions.append(Action(
                action_type="type",
                parameters={"text": "Hello World"},
                reasoning="Reasoning: the script detected main text editor field. Typing 'Hello World'."
            ))
        else:
            self._simulated_actions.append(Action(
                action_type="click",
                parameters={"x": 480, "y": 480},
                reasoning="Reasoning: Visual bounding box matches layout. Clicking target coordinates."
            ))

        self._simulated_actions.append(Action(
            action_type="done",
            reasoning="Reasoning: Task complete according to the script comparison threshold. Ending run."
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
        return Action(action_type="done", reasoning="Reasoning: script finished.")

    def execute_action(self, action: Action) -> bool:
        if action.action_type == "wait":
            time.sleep(action.parameters.get("seconds", 1.0))
        return True

    def get_state(self) -> dict[str, Any]:
        return {
            "step_count": self._step_count,
            "agent": "scripted_parser",
            "task_id": self._task_id,
            "variant": self._variant_name,
            "focus_aware": False
        }

    def signals_done(self) -> bool:
        return self._done

    def teardown(self) -> None:
        if self._should_succeed:
            satisfy_success_criteria(self._task_id)
