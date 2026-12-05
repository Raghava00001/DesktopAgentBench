"""
Screenshot-only Claude agent using the computer-use toolset
(`computer_toolset_20260801`).

Screenshots are downscaled so they fit in 1280x800 (1920x1080 -> 1280x720),
and the model's coordinates are scaled back to screen pixels before input is
sent. Each toolset call becomes one harness step, logged as a harness Action
(left_click -> "click", key -> "hotkey", screenshot -> "observe", ...) so that
UAR/LHDI detection works on real agent traces.
"""

from __future__ import annotations

import base64
import io as _io
import time
from typing import Any

from PIL import Image

from src.agents.adapter import Action
from src.agents.claude._base import ClaudeAgentBase, PendingCall, _block_get
from src.platform.desktop_io import parse_combo

TOOLSET_TYPE = "computer_toolset_20260801"
TOOLSET_NAME = "computer"
MAX_W, MAX_H = 1280, 800
SETTLE_SECONDS = 0.4  # let the UI repaint before the next screenshot

_CLICKS = {"left_click": ("left", 1), "right_click": ("right", 1),
           "middle_click": ("middle", 1), "double_click": ("left", 2),
           "triple_click": ("left", 3)}
_OBSERVE = {"screenshot", "zoom", "cursor_position"}
MEMBERS = set(_CLICKS) | _OBSERVE | {
    "left_click_drag", "mouse_move", "left_mouse_down", "left_mouse_up",
    "scroll", "type", "key", "hold_key", "wait"}


def fit_scale(width: int, height: int, max_w: int = MAX_W, max_h: int = MAX_H) -> float:
    """Downscale factor (<= 1) so a width x height screen fits in max_w x max_h."""
    return min(1.0, max_w / width, max_h / height)


def encode_png(img: Image.Image) -> dict[str, Any]:
    buf = _io.BytesIO()
    img.convert("RGB").save(buf, format="PNG", optimize=True)
    return {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                        "data": base64.b64encode(buf.getvalue()).decode()}}



def _num(value: Any, default: Any, kind: type) -> Any:
    """Parse a numeric tool input; None or junk falls back to the default."""
    try:
        return kind(value) if value is not None else default
    except (TypeError, ValueError):
        return default

class ClaudeComputerUseAgent(ClaudeAgentBase):
    """Claude driving the desktop from screenshots only."""

    def name(self) -> str:
        return "claude_cua"

    def _reset(self) -> None:
        super()._reset()
        self._scale = 1.0
        self._screen = (1920, 1080)

    # ----------------------------------------------------------- prompts/tools

    def _system_prompt(self) -> str:
        w, h = (round(self._screen[0] * self._scale), round(self._screen[1] * self._scale))
        return (
            "You are operating a Windows 11 desktop through the computer tool. "
            f"Screenshots are {w}x{h} pixels; give coordinates in that space. "
            "Take a screenshot whenever you need to see the current state, and check "
            "the result of each action before moving on. Use only the applications "
            "the task needs, and do not change system settings unless the task asks."
        )

    def _tools(self) -> list[dict[str, Any]]:
        return [{"type": TOOLSET_TYPE}]

    def _accepts(self, block: Any) -> bool:
        ts = _block_get(block, "toolset_name")
        return ts == TOOLSET_NAME or (ts is None and _block_get(block, "name") in MEMBERS)

    # ------------------------------------------------------------ observation

    def _scaled_capture(self, img: Image.Image | None = None) -> Image.Image:
        img = img if img is not None else self._io.capture()
        self._screen = img.size
        self._scale = fit_scale(*img.size)
        if self._scale < 1.0:
            img = img.resize((round(img.width * self._scale), round(img.height * self._scale)),
                             Image.LANCZOS)
        return img

    def _observation_blocks(self, screenshot: Image.Image,
                            a11y_tree: dict[str, Any] | None) -> list[dict[str, Any]]:
        return [encode_png(self._scaled_capture(screenshot))]

    def _to_screen(self, xy: Any) -> tuple[int, int] | None:
        if not xy:
            return None
        x, y = xy
        return (round(float(x) / self._scale), round(float(y) / self._scale))

    # ---------------------------------------------------------------- mapping

    def _to_action(self, block: Any) -> Action:
        name = _block_get(block, "name")
        inp = dict(_block_get(block, "input", {}) or {})
        mods = parse_combo(inp["text"]) if inp.get("text") and name in set(_CLICKS) | {"scroll", "left_click_drag"} else []
        pt = self._to_screen(inp.get("coordinate"))
        x, y = (pt if pt else (None, None))
        if name in _OBSERVE:
            p = {"tool": name}
            if name == "zoom":
                p["region"] = inp.get("region")
            return Action("observe", p)
        if name in _CLICKS:
            button, clicks = _CLICKS[name]
            return Action("click", {"x": x, "y": y, "button": button, "clicks": clicks,
                                    "modifiers": mods})
        if name == "left_click_drag":
            s = self._to_screen(inp.get("start_coordinate"))
            return Action("drag", {"start_x": s[0] if s else None, "start_y": s[1] if s else None,
                                   "end_x": x, "end_y": y, "modifiers": mods})
        if name == "mouse_move":
            return Action("mouse_move", {"x": x, "y": y})
        if name == "left_mouse_down":
            return Action("mouse_down", {})
        if name == "left_mouse_up":
            return Action("mouse_up", {})
        if name == "scroll":
            return Action("scroll", {"x": x, "y": y, "direction": inp.get("scroll_direction", "down"),
                                     "amount": _num(inp.get("scroll_amount"), 3, int), "modifiers": mods})
        if name == "type":
            return Action("type", {"text": inp.get("text", "")})
        if name == "key":
            return Action("hotkey", {"keys": parse_combo(inp.get("text", "")),
                                     "repeat": max(1, _num(inp.get("repeat"), 1, int))})
        if name == "hold_key":
            return Action("hold_key", {"keys": parse_combo(inp.get("text", "")),
                                       "seconds": _num(inp.get("duration"), 1.0, float)})
        if name == "wait":
            return Action("wait", {"seconds": _num(inp.get("duration"), 1.0, float)})
        return Action("unknown", {"tool": name})

    # -------------------------------------------------------------- execution

    def _result(self, call: PendingCall, content: list[dict[str, Any]] | str,
                is_error: bool = False) -> dict[str, Any]:
        res: dict[str, Any] = {"type": "tool_result", "tool_use_id": _block_get(call.block, "id"),
                               "toolset_name": TOOLSET_NAME, "content": content}
        if is_error:
            res["is_error"] = True
        return res

    def _error_result(self, call: PendingCall, message: str) -> dict[str, Any]:
        return self._result(call, message, is_error=True)

    def _run_call(self, call: PendingCall) -> dict[str, Any]:
        io = self._io
        name = _block_get(call.block, "name")
        inp = dict(_block_get(call.block, "input", {}) or {})
        p = call.action.parameters

        if name == "screenshot":
            return self._result(call, [encode_png(self._scaled_capture())])
        if name == "zoom":
            region = inp.get("region")
            if not isinstance(region, (list, tuple)) or len(region) != 4:
                return self._error_result(call, "zoom needs region [x0, y0, x1, y1]")
            x0, y0, x1, y1 = [float(v) for v in region]
            full = io.capture()
            s = fit_scale(*full.size)
            # Clamp to the screen; reject an empty or inverted box.
            box = (max(0, round(min(x0, x1) / s)), max(0, round(min(y0, y1) / s)),
                   min(full.width, round(max(x0, x1) / s)), min(full.height, round(max(y0, y1) / s)))
            if box[2] - box[0] < 1 or box[3] - box[1] < 1:
                return self._error_result(call, f"zoom region {region} is empty or off-screen")
            crop = full.crop(box)
            k = fit_scale(*crop.size)
            if k < 1.0:
                crop = crop.resize((round(crop.width * k), round(crop.height * k)), Image.LANCZOS)
            return self._result(call, [encode_png(crop)])
        if name == "cursor_position":
            cx, cy = io.cursor_position()
            return self._result(call, f"X={round(cx * self._scale)},Y={round(cy * self._scale)}")
        if name in _CLICKS:
            io.click(p["x"], p["y"], button=p["button"], clicks=p["clicks"],
                     modifiers=p.get("modifiers"))
        elif name == "left_click_drag":
            io.drag(p["start_x"], p["start_y"], p["end_x"], p["end_y"], modifiers=p.get("modifiers"))
        elif name == "mouse_move":
            io.move(p["x"], p["y"])
        elif name == "left_mouse_down":
            io.mouse_down()
        elif name == "left_mouse_up":
            io.mouse_up()
        elif name == "scroll":
            io.scroll(p["x"], p["y"], p["direction"], p["amount"], modifiers=p.get("modifiers"))
        elif name == "type":
            io.type_text(p["text"])
        elif name == "key":
            io.key(inp.get("text", ""), repeat=p.get("repeat", 1))
        elif name == "hold_key":
            io.hold_key(inp.get("text", ""), p["seconds"])
        elif name == "wait":
            time.sleep(max(0.0, min(p["seconds"], 30.0)))
        else:
            return self._result(call, f"Unsupported action: {name}", is_error=True)
        if name not in ("wait",):
            time.sleep(SETTLE_SECONDS)
        return self._result(call, "OK")
