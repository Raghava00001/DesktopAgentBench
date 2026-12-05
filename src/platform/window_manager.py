"""
Window manager for DesktopAgentBench.

Higher-level window operations: finding target app windows,
waiting for windows to appear, and managing window state.
"""

from __future__ import annotations

import logging
import time

# pyrefly: ignore [missing-import]
from src.platform.win32_utils import (
    WindowInfo,
    find_windows_by_title,
    find_windows_by_process,
    get_window_text,
    get_window_rect,
    is_window_visible,
    is_window_valid,
    set_foreground_window,
)

logger = logging.getLogger(__name__)

# How each task app's main window is recognised on Windows 11. Matching on a
# bare substring of the app id fails for some apps ("msedge" never appears in
# an Edge title) and can pick an unrelated window (an editor showing
# "notepad_001.json"), so match how the title *ends* and, where the title is
# not distinctive, the window class.
APP_WINDOWS: dict[str, dict[str, tuple[str, ...]]] = {
    "notepad":  {"suffixes": ("Notepad",), "classes": ("Notepad",)},
    "calc":     {"suffixes": ("Calculator",), "classes": ()},
    "paint":    {"suffixes": ("Paint",), "classes": ("MSPaintApp",)},
    "settings": {"suffixes": ("Settings",), "classes": ()},
    "explorer": {"suffixes": ("File Explorer",), "classes": ("CabinetWClass",)},
    "msedge":   {"suffixes": ("Microsoft Edge",), "classes": ()},
    "taskmgr":  {"suffixes": ("Task Manager",), "classes": ("TaskManagerWindow",)},
}

# Zero-width and non-breaking characters some apps put in titles
# (Edge writes "Microsoft​ Edge").
_INVISIBLE = dict.fromkeys(map(ord, "​‌‍⁠﻿"), None)


def normalise_title(title: str) -> str:
    return " ".join(title.translate(_INVISIBLE).replace(" ", " ").split())


def matches_app(app: str, title: str, class_name: str) -> bool:
    """True if a window with this title/class is the main window of `app`."""
    spec = APP_WINDOWS.get(app.lower())
    if spec is None:
        return app.lower() in title.lower()
    t = normalise_title(title).lower()
    if any(t == s.lower() or t.endswith(" - " + s.lower()) or t.endswith(" " + s.lower())
           for s in spec["suffixes"]):
        return True
    return class_name in spec["classes"]


class WindowManager:
    """Manages window discovery and manipulation for benchmark tasks."""

    def find_app_window(
        self,
        title_hint: str | None = None,
        process_id: int | None = None,
        process_name: str | None = None,
    ) -> WindowInfo | None:
        """
        Find the primary window of a target application.

        Tries in order:
        1. By window title substring
        2. By process ID
        3. By process name -> PID -> windows
        """
        if title_hint:
            windows = find_windows_by_title(title_hint)
            if windows:
                # Prefer the largest visible window
                windows.sort(key=lambda w: w.rect.width * w.rect.height, reverse=True)
                return windows[0]

        if process_id:
            windows = find_windows_by_process(process_id)
            if windows:
                windows.sort(key=lambda w: w.rect.width * w.rect.height, reverse=True)
                return windows[0]

        if process_name:
            pid = self._get_pid_by_name(process_name)
            if pid:
                windows = find_windows_by_process(pid)
                if windows:
                    windows.sort(key=lambda w: w.rect.width * w.rect.height, reverse=True)
                    return windows[0]

        return None

    def find_task_window(self, app: str) -> WindowInfo | None:
        """Find the main window of a task app (see APP_WINDOWS); largest match wins."""
        matches = [w for w in self.get_all_visible_windows()
                   if matches_app(app, w.title, w.class_name)]
        if not matches:
            return None
        matches.sort(key=lambda w: w.rect.width * w.rect.height, reverse=True)
        return matches[0]

    def wait_for_task_window(
        self, app: str, timeout_seconds: float = 3.0, poll_interval: float = 0.25,
    ) -> WindowInfo | None:
        """Poll find_task_window until it finds a window or the timeout passes."""
        deadline = time.time() + timeout_seconds
        while True:
            window = self.find_task_window(app)
            if window or time.time() >= deadline:
                if not window:
                    logger.warning(f"No window found for task app '{app}'")
                return window
            time.sleep(poll_interval)

    def wait_for_window(
        self,
        title_hint: str,
        timeout_seconds: float = 30.0,
        poll_interval: float = 0.5,
    ) -> WindowInfo | None:
        """
        Wait for a window with the given title to appear.

        Returns the WindowInfo when found, or None on timeout.
        """
        deadline = time.time() + timeout_seconds

        while time.time() < deadline:
            window = self.find_app_window(title_hint=title_hint)
            if window:
                logger.debug(f"Window found: '{window.title}' (hwnd={window.hwnd})")
                return window
            time.sleep(poll_interval)

        logger.warning(f"Timed out waiting for window: '{title_hint}'")
        return None

    def focus_window(self, hwnd: int) -> bool:
        """Bring a window to the foreground and give it focus."""
        if not is_window_valid(hwnd):
            return False
        return set_foreground_window(hwnd)

    def get_all_visible_windows(self) -> list[WindowInfo]:
        """Return info for all visible top-level windows."""
        results: list[WindowInfo] = []

        # pyrefly: ignore [missing-import]
        from src.platform.win32_utils import enum_windows, get_window_class, get_window_process_id

        def _collect(hwnd: int) -> bool:
            if is_window_visible(hwnd):
                title = get_window_text(hwnd)
                if title:  # skip untitled windows
                    results.append(WindowInfo(
                        hwnd=hwnd,
                        title=title,
                        class_name=get_window_class(hwnd),
                        rect=get_window_rect(hwnd),
                        is_visible=True,
                        process_id=get_window_process_id(hwnd),
                    ))
            return True

        enum_windows(_collect)
        return results

    @staticmethod
    def _get_pid_by_name(process_name: str) -> int | None:
        """Find the PID of a running process by name."""
        try:
            import subprocess
            result = subprocess.run(
                ["tasklist", "/FI", f"IMAGENAME eq {process_name}", "/FO", "CSV", "/NH"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            for line in result.stdout.strip().split("\n"):
                parts = line.strip('"').split('","')
                if len(parts) >= 2 and process_name.lower() in parts[0].lower():
                    return int(parts[1])
        except Exception as e:
            logger.debug(f"PID lookup failed for {process_name}: {e}")
        return None
