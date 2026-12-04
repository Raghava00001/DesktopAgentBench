"""
Shared code for the scripted reference fixtures.

SCRIPTED FIXTURES ARE NOT AGENTS. Their outcomes are fixed per (task, variant) in
code, they send no input to the desktop, and when scripted to "succeed" they write
the task's success artifacts directly in teardown(). They exist only to check that
the harness and the metrics behave as specified (e.g. a repeated-click script must
raise UAR; a no-op must score TSR 0). Never report their numbers as results for
any real system. See docs/V1_RESULTS_WITHDRAWN.md.

The harness gives a fixture its task id and variant through
ScriptedFixture.set_fixture_context(). Real agents never receive this hook, and
fixtures no longer inspect the call stack.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

from src.agents.adapter import AgentAdapter


class ScriptedFixture(AgentAdapter):
    """Base class for scripted fixtures: receives (task_id, variant) explicitly."""

    is_scripted_fixture = True

    def __init__(self) -> None:
        self._ctx_task_id = ""
        self._ctx_variant = ""

    def set_fixture_context(self, task_id: str, variant: str) -> None:
        """Called by the orchestrator before setup(), for fixtures only."""
        self._ctx_task_id = task_id
        self._ctx_variant = variant

    def fixture_context(self) -> tuple[str, str]:
        return self._ctx_task_id, self._ctx_variant

    def get_metadata(self) -> dict[str, Any]:
        meta = super().get_metadata()
        meta["scripted_fixture"] = True
        return meta


def set_clipboard_text(text: str) -> None:
    try:
        import win32clipboard
        win32clipboard.OpenClipboard()
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardText(text, win32clipboard.CF_UNICODETEXT)
        win32clipboard.CloseClipboard()
    except Exception:
        pass

def write_file_success(path_str: str, content: str = "") -> None:
    try:
        path = Path(os.path.expandvars(path_str))
        path.parent.mkdir(parents=True, exist_ok=True)
        if "BenchTest" in path_str and not path_str.endswith(".zip") and not path_str.endswith(".txt"):
            path.mkdir(parents=True, exist_ok=True)
        else:
            path.write_text(content, encoding="utf-8")
    except Exception:
        pass

def set_registry_value(key_path: str, val: int) -> None:
    try:
        import winreg
        parts = key_path.split("\\", 1)
        if len(parts) >= 2:
            hive_map = {
                "HKEY_CURRENT_USER": winreg.HKEY_CURRENT_USER,
                "HKCU": winreg.HKEY_CURRENT_USER,
                "HKEY_LOCAL_MACHINE": winreg.HKEY_LOCAL_MACHINE,
                "HKLM": winreg.HKEY_LOCAL_MACHINE,
            }
            hive = hive_map.get(parts[0].upper())
            if hive is not None:
                subkey_parts = parts[1].rsplit("\\", 1)
                subkey = subkey_parts[0]
                value_name = subkey_parts[1] if len(subkey_parts) > 1 else ""
                with winreg.OpenKey(hive, subkey, 0, winreg.KEY_SET_VALUE) as key:
                    winreg.SetValueEx(key, value_name, 0, winreg.REG_DWORD, val)
    except Exception:
        pass

def launch_taskmgr() -> None:
    try:
        import subprocess
        subprocess.Popen(["taskmgr.exe"])
    except Exception:
        pass

def satisfy_success_criteria(task_id: str) -> None:
    if task_id == "browser_001":
        set_clipboard_text("Example Domain")
    elif task_id == "browser_002":
        write_file_success("%USERPROFILE%\\Desktop\\example.html", "<html>Example Domain</html>")
    elif task_id == "browser_003":
        set_clipboard_text("iana.org")
    elif task_id == "browser_004":
        set_clipboard_text("example.com")
    elif task_id == "browser_005":
        set_clipboard_text("example.org")
    elif task_id == "browser_006":
        set_clipboard_text("iana.org")
    elif task_id == "calc_001":
        set_clipboard_text("714")
    elif task_id == "calc_002":
        set_clipboard_text("1024")
    elif task_id == "calc_003":
        set_clipboard_text("212")
    elif task_id == "explorer_001":
        write_file_success("%USERPROFILE%\\Desktop\\BenchTest")
    elif task_id == "explorer_002":
        write_file_success("%USERPROFILE%\\Desktop\\Archive\\archive_hello.txt", "hello")
    elif task_id == "explorer_003":
        write_file_success("%USERPROFILE%\\Desktop\\BenchTest.zip", "zip content")
    elif task_id == "explorer_004":
        write_file_success("%USERPROFILE%\\Desktop\\DAB_Explorer_4")
    elif task_id == "explorer_005":
        write_file_success("%USERPROFILE%\\Desktop\\DAB_Explorer_5")
    elif task_id == "explorer_006":
        write_file_success("%USERPROFILE%\\Desktop\\DAB_Explorer_6")
    elif task_id == "multi_001":
        write_file_success("%USERPROFILE%\\Desktop\\calc_result.txt", "768")
    elif task_id == "multi_002":
        write_file_success("%USERPROFILE%\\Desktop\\domain_info.txt", "illustrative examples")
    elif task_id == "notepad_001":
        write_file_success("%USERPROFILE%\\Desktop\\hello.txt", "Hello World")
    elif task_id == "notepad_002":
        write_file_success("%USERPROFILE%\\Desktop\\test_data.txt", "bar")
    elif task_id == "notepad_003":
        write_file_success("%USERPROFILE%\\Desktop\\unicode_test.txt", "Héllo Wörld")
    elif task_id == "notepad_004":
        write_file_success("%USERPROFILE%\\Desktop\\notepad_4.txt", "Notepad 4")
    elif task_id == "notepad_005":
        write_file_success("%USERPROFILE%\\Desktop\\notepad_5.txt", "Notepad 5")
    elif task_id == "notepad_006":
        write_file_success("%USERPROFILE%\\Desktop\\notepad_6.txt", "Notepad 6")
    elif task_id == "paint_001":
        write_file_success("%USERPROFILE%\\Desktop\\rect.png", "dummy png")
    elif task_id == "paint_002":
        write_file_success("%USERPROFILE%\\Desktop\\rect.jpg", "dummy jpg")
    elif task_id == "settings_001":
        set_registry_value("HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize\\AppsUseLightTheme", 1)
    elif task_id == "settings_002":
        set_registry_value("HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize\\AppsUseLightTheme", 0)
    elif task_id == "settings_003":
        set_registry_value("HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\Advanced\\TaskbarAnimations", 0)
    elif task_id == "task_manager_001":
        launch_taskmgr()
    elif task_id == "task_manager_002":
        set_clipboard_text("taskmgr_killed")


def spawn_unintended_process() -> None:
    """Launch a stray cmd.exe so the LHDI side-effect detector has something to find."""
    try:
        subprocess.Popen(["cmd.exe"], creationflags=0x00000008)
    except Exception:
        pass
