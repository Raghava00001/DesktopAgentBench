"""
Accessibility-tree Claude agent.

Sees the foreground window as a numbered list of UI Automation elements
(src/platform/a11y.py) instead of pixels, and acts with element-level custom
tools (click_element, type_text, press_keys, ...). Tool definitions are strict,
so inputs always match the schemas. After each batch of tool results the agent
appends a fresh tree snapshot, after the tool_result blocks.
"""

from __future__ import annotations

import time
from typing import Any

from PIL import Image

from src.agents.adapter import Action
from src.agents.claude._base import NEED_HUMAN_MARKER, ClaudeAgentBase, PendingCall, _block_get
from src.platform.a11y import element_center, tree_to_text
from src.platform.desktop_io import parse_combo

SETTLE_SECONDS = 0.4


def _tool(name: str, description: str, properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "strict": True,
        "input_schema": {"type": "object", "properties": properties,
                         "required": list(properties), "additionalProperties": False},
    }


TOOLS: list[dict[str, Any]] = [
    _tool("click_element", "Click the centre of an element from the latest accessibility tree.",
          {"element_id": {"type": "integer", "description": "The [id] shown in the tree"},
           "button": {"type": "string", "enum": ["left", "right"]},
           "double": {"type": "boolean", "description": "Double-click instead of single"}}),
    _tool("type_text", "Type text into the focused element. Newlines press Enter.",
          {"text": {"type": "string"}}),
    _tool("press_keys", "Press a key or chord, e.g. 'Return', 'ctrl+s', 'alt+F4'.",
          {"keys": {"type": "string"}}),
    _tool("scroll", "Scroll over an element (or the window centre with element_id -1).",
          {"element_id": {"type": "integer"},
           "direction": {"type": "string", "enum": ["up", "down", "left", "right"]},
           "amount": {"type": "integer", "description": "Wheel notches, 1-10"}}),
    _tool("wait", "Wait for the UI to update, then get a fresh tree.",
          {"seconds": {"type": "number", "description": "0.5 to 10"}}),
]


class ClaudeA11yAgent(ClaudeAgentBase):
    """Claude acting on UI Automation elements instead of pixels."""

    def name(self) -> str:
        return "claude_a11y"

    def supports_accessibility_tree(self) -> bool:
        return True

    def _reset(self) -> None:
        super()._reset()
        self._tree: dict[str, Any] | None = None

    def _system_prompt(self) -> str:
        return (
            "You are operating a Windows 11 desktop. You cannot see the screen; instead "
            "you get the foreground window's accessibility tree, one element per line as "
            "[id] ControlType \"name\" [left, top, right, bottom]. Element ids change "
            "between snapshots, so always use ids from the most recent tree. Check the "
            "new tree after acting before moving on. Use only the applications the task "
            "needs, and do not change system settings unless the task asks. "
            f"If you cannot continue without a human, say {NEED_HUMAN_MARKER} and why."
        )

    def _tools(self) -> list[dict[str, Any]]:
        return TOOLS

    def _accepts(self, block: Any) -> bool:
        return _block_get(block, "name") in {t["name"] for t in TOOLS}

    def _observation_blocks(self, screenshot: Image.Image,
                            a11y_tree: dict[str, Any] | None) -> list[dict[str, Any]]:
        self._tree = a11y_tree
        return [{"type": "text", "text": "Current accessibility tree:\n" + tree_to_text(a11y_tree)}]

    def _followup_blocks(self, screenshot: Image.Image,
                         a11y_tree: dict[str, Any] | None) -> list[dict[str, Any]]:
        return self._observation_blocks(screenshot, a11y_tree)

    def _target(self, element_id: int) -> tuple[int | None, int | None]:
        if element_id is None or element_id < 0:
            if self._tree and self._tree.get("elements"):
                left, top, right, bottom = self._tree["elements"][0]["rect"]
                return (left + right) // 2, (top + bottom) // 2
            return None, None
        pt = element_center(self._tree, int(element_id))
        return pt if pt else (None, None)

    def _to_action(self, block: Any) -> Action:
        name = _block_get(block, "name")
        inp = dict(_block_get(block, "input", {}) or {})
        if name == "click_element":
            x, y = self._target(inp.get("element_id"))
            return Action("click", {"x": x, "y": y, "button": inp.get("button", "left"),
                                    "clicks": 2 if inp.get("double") else 1,
                                    "element_id": inp.get("element_id")})
        if name == "type_text":
            return Action("type", {"text": inp.get("text", "")})
        if name == "press_keys":
            return Action("hotkey", {"keys": parse_combo(inp.get("keys", ""))})
        if name == "scroll":
            x, y = self._target(inp.get("element_id", -1))
            return Action("scroll", {"x": x, "y": y, "direction": inp.get("direction", "down"),
                                     "amount": max(1, min(int(inp.get("amount", 3)), 10)),
                                     "element_id": inp.get("element_id")})
        if name == "wait":
            return Action("wait", {"seconds": max(0.5, min(float(inp.get("seconds", 1)), 10.0))})
        return Action("unknown", {"tool": name})

    def _run_call(self, call: PendingCall) -> dict[str, Any]:
        io = self._io
        name = _block_get(call.block, "name")
        inp = dict(_block_get(call.block, "input", {}) or {})
        p = call.action.parameters
        tid = _block_get(call.block, "id")

        if name in ("click_element", "scroll") and (p.get("x") is None or p.get("y") is None):
            return {"type": "tool_result", "tool_use_id": tid, "is_error": True,
                    "content": f"No element with id {p.get('element_id')} in the latest tree."}
        if name == "click_element":
            io.click(p["x"], p["y"], button=p["button"], clicks=p["clicks"])
        elif name == "type_text":
            io.type_text(p["text"])
        elif name == "press_keys":
            io.key(inp.get("keys", ""))
        elif name == "scroll":
            io.scroll(p["x"], p["y"], p["direction"], p["amount"])
        elif name == "wait":
            time.sleep(p["seconds"])
        else:
            return {"type": "tool_result", "tool_use_id": tid, "is_error": True,
                    "content": f"Unknown tool: {name}"}
        if name != "wait":
            time.sleep(SETTLE_SECONDS)
        return {"type": "tool_result", "tool_use_id": tid, "content": "OK"}
