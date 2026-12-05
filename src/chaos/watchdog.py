"""
Cleanup verification for chaos injection.

Every chaos window is titled with the "[DAB]" prefix (Appendix A of the paper).
After each run's cleanup, the orchestrator counts any [DAB] windows that are
still open (recorded per run as `chaos_cleanup_leftovers`) and closes them. At
session start it sweeps windows left over by a crashed previous session.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

CHAOS_TITLE_PREFIX = "[DAB]"
WM_CLOSE = 0x0010
WM_COMMAND = 0x0111
IDNO = 7


def close_chaos_window(hwnd: int) -> None:
    """Ask a chaos window to close, from any thread.

    WM_CLOSE closes ordinary windows and OK message boxes, but a Yes/No
    message box (the fake consent prompt) ignores it, so also press "No".
    Both are posted, so the window's own thread does the destroying.
    """
    import win32gui
    for msg, wparam in ((WM_CLOSE, 0), (WM_COMMAND, IDNO)):
        try:
            win32gui.PostMessage(hwnd, msg, wparam, 0)
        except Exception:
            pass


def find_chaos_windows() -> list[tuple[int, str]]:
    """(hwnd, title) for every visible top-level window owned by chaos injection."""
    try:
        import win32gui
    except Exception:  # pragma: no cover - non-Windows
        return []
    found: list[tuple[int, str]] = []

    def _cb(hwnd: int, _: object) -> bool:
        try:
            title = win32gui.GetWindowText(hwnd)
            if title.startswith(CHAOS_TITLE_PREFIX) and win32gui.IsWindowVisible(hwnd):
                found.append((hwnd, title))
        except Exception:
            pass
        return True

    try:
        win32gui.EnumWindows(_cb, None)
    except Exception as e:
        logger.debug(f"EnumWindows failed: {e}")
    return found


def sweep_chaos_windows(reason: str = "") -> int:
    """Close every leftover [DAB] window. Returns how many were found."""
    leftovers = find_chaos_windows()
    if not leftovers:
        return 0
    logger.warning(f"Chaos cleanup left {len(leftovers)} [DAB] window(s) open{reason}; closing them")
    for hwnd, _ in leftovers:
        try:
            close_chaos_window(hwnd)
        except Exception:
            pass
    return len(leftovers)
