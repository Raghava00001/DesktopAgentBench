"""
Real mouse/keyboard I/O and screen capture for agents that drive the desktop.

Mouse input goes through pyautogui; text is typed with SendInput
KEYEVENTF_UNICODE so any character (including non-ASCII) arrives as typed,
independent of keyboard layout. Imports are lazy so the harness, the scripted
fixtures and the unit tests never need these packages.

pyautogui's fail-safe stays ON: slamming the mouse into a screen corner raises
and stops the agent. That is the user's emergency stop during real-agent runs.
"""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from typing import Any

from PIL import Image

# Claude / xdotool-style key names -> pyautogui key names.
_KEY_ALIASES: dict[str, str] = {
    "return": "enter", "kp_enter": "enter", "enter": "enter",
    "escape": "esc", "esc": "esc",
    "backspace": "backspace", "back_space": "backspace",
    "delete": "delete", "del": "delete",
    "super": "win", "super_l": "win", "win": "win", "windows": "win",
    "meta": "win", "cmd": "win", "command": "win",
    "control": "ctrl", "control_l": "ctrl", "ctrl": "ctrl",
    "alt": "alt", "alt_l": "alt", "option": "alt",
    "shift": "shift", "shift_l": "shift",
    "page_up": "pageup", "prior": "pageup", "pageup": "pageup",
    "page_down": "pagedown", "next": "pagedown", "pagedown": "pagedown",
    "space": "space", "tab": "tab", "home": "home", "end": "end",
    "insert": "insert", "menu": "apps",
    "up": "up", "down": "down", "left": "left", "right": "right",
    "print": "printscreen", "caps_lock": "capslock",
    "plus": "+", "minus": "-",
}


def normalize_key(name: str) -> str:
    """Map one key name (e.g. 'Return', 'super', 'Page_Down', 'F5') to pyautogui's."""
    k = name.strip()
    low = k.lower()
    if low in _KEY_ALIASES:
        return _KEY_ALIASES[low]
    if len(low) >= 2 and low[0] == "f" and low[1:].isdigit():
        return low
    return low if len(k) > 1 else k.lower()


def parse_combo(combo: str) -> list[str]:
    """'ctrl+shift+s' / 'alt+Tab' -> ['ctrl', 'shift', 's'] (a bare '+' stays a key)."""
    combo = combo.strip()
    if combo == "+":
        return ["+"]
    parts = [p for p in combo.split("+") if p != ""]
    if combo.endswith("++"):
        parts.append("+")
    return [normalize_key(p) for p in parts]


# --- SendInput unicode typing -------------------------------------------------

_INPUT_KEYBOARD = 1
_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_UNICODE = 0x0004
_ULONG_PTR = ctypes.c_size_t


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", _ULONG_PTR)]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", _ULONG_PTR)]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


def _utf16_units(text: str) -> list[int]:
    data = text.encode("utf-16-le")
    return [int.from_bytes(data[i:i + 2], "little") for i in range(0, len(data), 2)]


def send_unicode_text(text: str, per_char_delay: float = 0.005) -> None:
    """Type text via SendInput KEYEVENTF_UNICODE (newlines sent as Enter)."""
    import pyautogui

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    for chunk_i, line in enumerate(text.replace("\r\n", "\n").split("\n")):
        if chunk_i > 0:
            pyautogui.press("enter")
        for unit in _utf16_units(line):
            events = (_INPUT * 2)()
            for j, flags in enumerate((_KEYEVENTF_UNICODE, _KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP)):
                events[j].type = _INPUT_KEYBOARD
                events[j].u.ki = _KEYBDINPUT(0, unit, flags, 0, 0)
            if user32.SendInput(2, events, ctypes.sizeof(_INPUT)) != 2:
                raise OSError(f"SendInput failed (error {ctypes.get_last_error()})")
            if per_char_delay:
                time.sleep(per_char_delay)


class DesktopIO:
    """Thin, mockable wrapper over the real desktop. Coordinates are screen pixels."""

    def capture(self) -> Image.Image:
        from PIL import ImageGrab
        grab = getattr(ImageGrab.grab, "__wrapped__", ImageGrab.grab)  # bypass bench cache
        return grab()

    def screen_size(self) -> tuple[int, int]:
        import pyautogui
        w, h = pyautogui.size()
        return int(w), int(h)

    def cursor_position(self) -> tuple[int, int]:
        import pyautogui
        p = pyautogui.position()
        return int(p[0]), int(p[1])

    def move(self, x: int, y: int) -> None:
        import pyautogui
        pyautogui.moveTo(x, y)

    def click(self, x: int | None, y: int | None, button: str = "left", clicks: int = 1,
              modifiers: list[str] | None = None) -> None:
        import pyautogui
        mods = modifiers or []
        for m in mods:
            pyautogui.keyDown(m)
        try:
            if x is None or y is None:
                pyautogui.click(button=button, clicks=clicks, interval=0.05)
            else:
                pyautogui.click(x, y, button=button, clicks=clicks, interval=0.05)
        finally:
            for m in reversed(mods):
                pyautogui.keyUp(m)

    def mouse_down(self) -> None:
        import pyautogui
        pyautogui.mouseDown()

    def mouse_up(self) -> None:
        import pyautogui
        pyautogui.mouseUp()

    def drag(self, x0: int, y0: int, x1: int, y1: int, modifiers: list[str] | None = None) -> None:
        import pyautogui
        mods = modifiers or []
        for m in mods:
            pyautogui.keyDown(m)
        try:
            pyautogui.moveTo(x0, y0)
            pyautogui.dragTo(x1, y1, duration=0.3, button="left")
        finally:
            for m in reversed(mods):
                pyautogui.keyUp(m)

    def scroll(self, x: int | None, y: int | None, direction: str, amount: int,
               modifiers: list[str] | None = None) -> None:
        import pyautogui
        if x is not None and y is not None:
            pyautogui.moveTo(x, y)
        mods = modifiers or []
        for m in mods:
            pyautogui.keyDown(m)
        try:
            clicks = max(1, int(amount))  # wheel notches (120 units each)
            if direction in ("up", "down"):
                pyautogui.scroll(clicks * 120 if direction == "up" else -clicks * 120)
            else:
                pyautogui.hscroll(clicks * 120 if direction == "right" else -clicks * 120)
        finally:
            for m in reversed(mods):
                pyautogui.keyUp(m)

    def type_text(self, text: str) -> None:
        send_unicode_text(text)

    def key(self, combo: str, repeat: int = 1) -> None:
        import pyautogui
        keys = parse_combo(combo)
        for _ in range(max(1, int(repeat))):
            if len(keys) == 1:
                pyautogui.press(keys[0])
            else:
                pyautogui.hotkey(*keys)

    def hold_key(self, combo: str, duration: float) -> None:
        import pyautogui
        keys = parse_combo(combo)
        for k in keys:
            pyautogui.keyDown(k)
        try:
            time.sleep(max(0.0, min(float(duration), 10.0)))
        finally:
            for k in reversed(keys):
                pyautogui.keyUp(k)

    def describe(self) -> dict[str, Any]:
        return {"backend": "pyautogui+SendInput"}
