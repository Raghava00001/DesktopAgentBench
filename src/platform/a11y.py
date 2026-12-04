"""
Accessibility (UI Automation) snapshot of the foreground window.

Returns a flat, bounded list of visible elements with numeric ids so a
text-only agent can refer to them ("click element 17"). Uses pywinauto's UIA
backend, imported lazily; on any failure returns None and the run continues
screenshot-only.
"""

from __future__ import annotations

import logging
import time
from collections import deque
from typing import Any

logger = logging.getLogger(__name__)

MAX_ELEMENTS = 300
MAX_DEPTH = 12
TIME_BUDGET_SECONDS = 2.0


def capture_foreground_tree(
    max_elements: int = MAX_ELEMENTS,
    max_depth: int = MAX_DEPTH,
    time_budget: float = TIME_BUDGET_SECONDS,
    hwnd: int | None = None,
) -> dict[str, Any] | None:
    """Breadth-first UIA snapshot of `hwnd` (default: foreground window), or None."""
    try:
        import win32gui
        from pywinauto import Desktop
    except Exception as e:  # pragma: no cover - optional dependency
        logger.debug(f"a11y unavailable: {e}")
        return None

    try:
        hwnd = hwnd or win32gui.GetForegroundWindow()
        if not hwnd:
            return None
        root = Desktop(backend="uia").window(handle=hwnd).wrapper_object()
    except Exception as e:
        logger.debug(f"a11y root failed: {e}")
        return None

    started = time.monotonic()
    elements: list[dict[str, Any]] = []
    truncated = False
    queue: deque[tuple[Any, int]] = deque([(root, 0)])
    while queue:
        if len(elements) >= max_elements or time.monotonic() - started > time_budget:
            truncated = True
            break
        node, depth = queue.popleft()
        try:
            info = node.element_info
            rect = info.rectangle
            box = [int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)]
            visible = box[2] > box[0] and box[3] > box[1]
            if visible:
                elements.append({
                    "id": len(elements),
                    "name": (info.name or "")[:120],
                    "control_type": info.control_type or "",
                    "automation_id": (getattr(info, "automation_id", "") or "")[:60],
                    "rect": box,
                    "enabled": bool(getattr(info, "enabled", True)),
                    "depth": depth,
                })
            if depth < max_depth:
                for child in node.children():
                    queue.append((child, depth + 1))
        except Exception:
            continue

    try:
        title = win32gui.GetWindowText(hwnd)
    except Exception:
        title = ""
    return {"window_title": title, "hwnd": int(hwnd), "elements": elements, "truncated": truncated}


def tree_to_text(tree: dict[str, Any] | None, max_lines: int = MAX_ELEMENTS) -> str:
    """Compact text rendering used in prompts: one element per line."""
    if not tree:
        return "(accessibility tree unavailable)"
    lines = [f'Foreground window: "{tree.get("window_title", "")}"']
    for el in tree.get("elements", [])[:max_lines]:
        indent = "  " * min(int(el.get("depth", 0)), 8)
        name = el.get("name", "").replace("\n", " ")
        flag = "" if el.get("enabled", True) else " [disabled]"
        lines.append(f'{indent}[{el["id"]}] {el.get("control_type", "")} "{name}" {el["rect"]}{flag}')
    if tree.get("truncated"):
        lines.append("(tree truncated)")
    return "\n".join(lines)


def element_center(tree: dict[str, Any] | None, element_id: int) -> tuple[int, int] | None:
    if not tree:
        return None
    for el in tree.get("elements", []):
        if el["id"] == element_id:
            left, top, right, bottom = el["rect"]
            return (left + right) // 2, (top + bottom) // 2
    return None
