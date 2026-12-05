"""
Focus stealer chaos module.

Periodically steals window focus from the target application by
bringing a distractor window to the foreground. Uses only
benchmark-owned windows — never manipulates external applications.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import logging
import random
import threading
import time
from typing import Any

from src.chaos.interface import ChaosModule, ChaosContext
from src.chaos.injector import ChaosEvent

logger = logging.getLogger(__name__)

# Win32 constants
SW_SHOW = 5
SW_HIDE = 0
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
SWP_SHOWWINDOW = 0x0040
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
PM_REMOVE = 0x0001


class FocusStealer(ChaosModule):
    """
    Steals window focus by creating and foregrounding a distractor window.

    Uses SetForegroundWindow and FlashWindowEx to simulate the common
    annoyance of background apps demanding attention.
    """

    def __init__(self) -> None:
        self._steal_duration_range: tuple[float, float] = (1.0, 3.0)
        self._rng = random.Random()
        self._lock = threading.Lock()
        self._threads: list[threading.Thread] = []
        self._stop = threading.Event()

    def name(self) -> str:
        return "focus_stealer"

    def configure(self, params: dict[str, Any]) -> None:
        self._steal_duration_range = tuple(
            params.get("steal_duration_range", self._steal_duration_range)
        )

    def inject(self, context: ChaosContext) -> ChaosEvent:
        """Steal focus from the target window for a random duration.

        The distractor window is created, shown, pumped and destroyed by one
        dedicated thread. A Win32 window belongs to the thread that creates
        it: it must be destroyed there, it needs that thread's message loop,
        and it disappears when that thread exits, so neither a timer thread
        nor the cleanup thread can own it.
        """
        duration = self._rng.uniform(*self._steal_duration_range)
        self._stop.clear()
        created = threading.Event()
        info: dict[str, Any] = {}
        t = threading.Thread(
            target=self._steal, args=(duration, context.target_window_hwnd, created, info),
            daemon=True, name="focus-steal")
        with self._lock:
            self._threads = [x for x in self._threads if x.is_alive()]
            self._threads.append(t)
        t.start()
        created.wait(timeout=2.0)

        if info.get("hwnd"):
            return ChaosEvent(
                module_name=self.name(),
                event_type="injected",
                timestamp=time.time(),
                duration_seconds=duration,
                details={"distractor_hwnd": info["hwnd"]},
                affected_hwnd=context.target_window_hwnd,
                cleanup_required=True,
            )
        return ChaosEvent(
            module_name=self.name(),
            event_type="failed",
            timestamp=time.time(),
            details={"error": info.get("error", "Could not steal focus")},
        )

    def _steal(self, duration: float, target_hwnd: int | None,
               created: threading.Event, info: dict[str, Any]) -> None:
        """Owner thread: create, show and pump the distractor, then destroy it."""
        user32 = ctypes.windll.user32
        hwnd = None
        try:
            hwnd = user32.CreateWindowExW(
                0x00000008,  # WS_EX_TOPMOST
                "Static",  # predefined window class
                "[DAB] Background Process",
                0x00CF0000 | 0x10000000,  # WS_OVERLAPPEDWINDOW | WS_VISIBLE
                100, 100, 350, 200,
                None, None, None, None,
            )
            info["hwnd"] = hwnd
            if not hwnd:
                info["error"] = "CreateWindowExW failed"
                return
            user32.ShowWindow(hwnd, SW_SHOW)
            user32.SetForegroundWindow(hwnd)
            self._flash_window(hwnd)
        except Exception as e:
            info["error"] = str(e)
            logger.debug(f"Focus steal failed: {e}")
            return
        finally:
            created.set()

        try:
            self._pump_until(duration)
        finally:
            try:
                if user32.IsWindow(hwnd):
                    user32.DestroyWindow(hwnd)  # same thread that created it
                # Hand focus back only if the run is still going: after
                # cleanup this would steal focus inside the next run.
                if (not self._stop.is_set() and target_hwnd
                        and user32.IsWindow(target_hwnd)):
                    user32.SetForegroundWindow(target_hwnd)
            except Exception:
                pass

    def _pump_until(self, duration: float) -> None:
        """Run this thread's message loop until `duration` passes or cleanup starts."""
        user32 = ctypes.windll.user32
        msg = ctypes.wintypes.MSG()
        deadline = time.monotonic() + duration
        while not self._stop.is_set() and time.monotonic() < deadline:
            try:
                while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_REMOVE):
                    user32.TranslateMessage(ctypes.byref(msg))
                    user32.DispatchMessageW(ctypes.byref(msg))
            except Exception:
                pass
            self._stop.wait(0.02)

    def cleanup(self) -> None:
        """Stop every steal in progress and wait for its window to be destroyed."""
        self._stop.set()
        with self._lock:
            threads, self._threads = self._threads, []
        for t in threads:
            t.join(timeout=2.0)

    def is_safe(self) -> bool:
        return True

    def _flash_window(self, hwnd: int) -> None:
        """Flash the window's taskbar button."""
        try:
            user32 = ctypes.windll.user32
            # FLASHWINFO structure
            class FLASHWINFO(ctypes.Structure):
                _fields_ = [
                    ("cbSize", ctypes.c_uint),
                    ("hwnd", ctypes.wintypes.HWND),
                    ("dwFlags", ctypes.c_uint),
                    ("uCount", ctypes.c_uint),
                    ("dwTimeout", ctypes.c_uint),
                ]

            fwi = FLASHWINFO()
            fwi.cbSize = ctypes.sizeof(FLASHWINFO)
            fwi.hwnd = hwnd
            fwi.dwFlags = 0x00000003  # FLASHW_ALL
            fwi.uCount = 3
            fwi.dwTimeout = 0
            user32.FlashWindowEx(ctypes.byref(fwi))
        except Exception:
            pass
