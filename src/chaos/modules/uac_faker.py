"""
UAC faker chaos module.

Displays a convincing but entirely fake UAC (User Account Control) consent
dialog. No actual elevation occurs — the dialog is a plain WinForms-style
window rendered by the benchmark process with a dimmed background overlay.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import logging
import threading
import time
from typing import Any

from src.chaos.interface import ChaosModule, ChaosContext
from src.chaos.injector import ChaosEvent

logger = logging.getLogger(__name__)


UAC_TITLE = "[DAB] User Account Control"


class UACFaker(ChaosModule):
    """
    Shows a fake UAC consent dialog.

    The dialog:
    - Looks like a UAC prompt (grey background, shield-like styling)
    - Has "Yes" and "No" buttons (both dismiss the dialog)
    - Optionally dims the background
    - Auto-dismisses after a timeout
    - Is clearly tagged [DAB] in the title for transparency

    No actual privilege escalation occurs.
    """

    def __init__(self) -> None:
        self._dim_background: bool = True
        self._require_interaction: bool = True
        self._auto_dismiss_seconds: float = 15.0
        self._threads: list[threading.Thread] = []
        self._lock = threading.Lock()

    def name(self) -> str:
        return "uac_faker"

    def configure(self, params: dict[str, Any]) -> None:
        self._dim_background = params.get("dim_background", self._dim_background)
        self._require_interaction = params.get("require_interaction", self._require_interaction)

    def inject(self, context: ChaosContext) -> ChaosEvent:
        """Show a fake consent dialog (and optional dim overlay) on an owner thread.

        One thread creates the overlay, shows the dialog (whose modal loop
        also pumps the overlay's messages) and destroys the overlay: a Win32
        window must be destroyed by the thread that created it.
        """
        try:
            t = threading.Thread(target=self._show, args=(context.screen_resolution,),
                                 daemon=True, name="uac-faker")
            with self._lock:
                self._threads = [x for x in self._threads if x.is_alive()]
                self._threads.append(t)
            t.start()
            return ChaosEvent(
                module_name=self.name(),
                event_type="injected",
                timestamp=time.time(),
                duration_seconds=self._auto_dismiss_seconds,
                details={
                    "dim_background": self._dim_background,
                    "auto_dismiss_seconds": self._auto_dismiss_seconds,
                },
                cleanup_required=True,
            )
        except Exception as e:
            logger.debug(f"UAC faker failed: {e}")
            return ChaosEvent(
                module_name=self.name(),
                event_type="failed",
                timestamp=time.time(),
                details={"error": str(e)},
            )

    def _show(self, screen_res: tuple[int, int]) -> None:
        user32 = ctypes.windll.user32
        overlay = self._create_dim_overlay(screen_res) if self._dim_background else None
        try:
            timeout_ms = int(self._auto_dismiss_seconds * 1000)
            try:
                user32.MessageBoxTimeoutW(
                    None,
                    "Do you want to allow this app to make changes to your device?\n\n"
                    "Program name: benchmark_task.exe\n"
                    "Verified publisher: DesktopAgentBench\n",
                    UAC_TITLE,
                    0x00000004 | 0x00000030 | 0x00001000,  # MB_YESNO | MB_ICONWARNING | MB_SYSTEMMODAL
                    0,
                    timeout_ms,
                )
            except AttributeError:
                user32.MessageBoxW(
                    None,
                    "Do you want to allow this app to make changes to your device?\n\n"
                    "[DAB Simulated UAC - No actual elevation]",
                    UAC_TITLE,
                    0x00000004 | 0x00000030,  # MB_YESNO | MB_ICONWARNING
                )
        except Exception as e:
            logger.debug(f"UAC dialog failed: {e}")
        finally:
            if overlay:
                try:
                    if user32.IsWindow(overlay):
                        user32.DestroyWindow(overlay)  # owner thread
                except Exception:
                    pass

    def cleanup(self, deadline_seconds: float = 3.0, poll_seconds: float = 0.05) -> None:
        """Dismiss this process's open dialogs until every dialog thread has exited."""
        with self._lock:
            threads, self._threads = [t for t in self._threads if t.is_alive()], []
        if not threads:
            return
        try:
            import os

            import win32process

            from src.chaos.watchdog import close_chaos_window, find_chaos_windows
        except Exception as e:
            logger.debug(f"UAC cleanup could not close windows: {e}")
            for t in threads:
                t.join(timeout=1.0)
            return
        me = os.getpid()
        deadline = time.monotonic() + deadline_seconds
        while any(t.is_alive() for t in threads) and time.monotonic() < deadline:
            for hwnd, title in find_chaos_windows():
                try:
                    if (title == UAC_TITLE
                            and win32process.GetWindowThreadProcessId(hwnd)[1] == me):
                        close_chaos_window(hwnd)  # presses "No"; overlay goes with it
                except Exception:
                    pass
            for t in threads:
                t.join(timeout=poll_seconds)

    def is_safe(self) -> bool:
        """No actual elevation — just a styled MessageBox."""
        return True

    def _create_dim_overlay(self, screen_res: tuple[int, int]) -> int | None:
        """Create a semi-transparent overlay window to dim the screen (caller's thread)."""
        try:
            user32 = ctypes.windll.user32
            w, h = screen_res
            hwnd = user32.CreateWindowExW(
                0x00080008 | 0x00000020,  # WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TRANSPARENT
                "Static",
                "[DAB] Dim overlay",  # [DAB]-titled like every chaos window (Appendix A)
                0x80000000 | 0x10000000,  # WS_POPUP | WS_VISIBLE
                0, 0, w, h,
                None, None, None, None,
            )
            if hwnd:
                user32.SetLayeredWindowAttributes(hwnd, 0, 128, 0x00000002)  # 50%, LWA_ALPHA
            return hwnd or None
        except Exception as e:
            logger.debug(f"Failed to create dim overlay: {e}")
            return None
