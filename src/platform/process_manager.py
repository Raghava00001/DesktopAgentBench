"""
Process manager for DesktopAgentBench.

Handles launching, monitoring, and terminating applications
required by benchmark tasks.
"""

from __future__ import annotations

import logging
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class ManagedProcess:
    """A process launched and managed by the benchmark."""
    name: str
    process: subprocess.Popen
    pid: int
    launched_at: float
    command: list[str]


class ProcessManager:
    """Launches and manages application processes for benchmark tasks."""

    def __init__(self) -> None:
        self._processes: dict[str, ManagedProcess] = {}

    def launch(
        self,
        name: str,
        command: str | list[str],
        wait_seconds: float = 2.0,
        cwd: str | Path | None = None,
    ) -> ManagedProcess:
        """
        Launch an application process.

        Args:
            name: Friendly name for the process.
            command: Command to execute (string or list).
            wait_seconds: Time to wait for the process to start.
            cwd: Working directory for the process.

        Returns:
            ManagedProcess record.
        """
        if isinstance(command, str):
            import shlex
            # posix=False keeps Windows backslashes and quoted paths with spaces intact.
            command_list = [c.strip('"') for c in shlex.split(command, posix=False)]
        else:
            command_list = list(command)

        logger.info(f"Launching process '{name}': {command_list}")

        try:
            proc = subprocess.Popen(
                command_list,
                cwd=cwd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
            )

            time.sleep(wait_seconds)

            managed = ManagedProcess(
                name=name,
                process=proc,
                pid=proc.pid,
                launched_at=time.time(),
                command=command_list,
            )
            self._processes[name] = managed
            logger.info(f"Process '{name}' launched with PID {proc.pid}")
            return managed

        except Exception as e:
            logger.error(f"Failed to launch '{name}': {e}")
            raise

    def terminate(self, name: str, timeout: float = 5.0) -> bool:
        """
        Gracefully terminate a managed process.

        Falls back to force-kill after timeout.
        """
        managed = self._processes.get(name)
        if not managed:
            logger.warning(f"Process '{name}' not found in managed processes")
            return False

        proc = managed.process

        try:
            proc.terminate()
            try:
                proc.wait(timeout=timeout)
                logger.info(f"Process '{name}' terminated gracefully")
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=0.2)
                logger.warning(f"Process '{name}' force-killed after timeout")

            del self._processes[name]
            return True

        except Exception as e:
            logger.error(f"Failed to terminate '{name}': {e}")
            return False

    def terminate_all(self) -> None:
        """Terminate all managed processes."""
        names = list(self._processes.keys())
        for name in names:
            self.terminate(name)

    def is_running(self, name: str) -> bool:
        """Check if a managed process is still running."""
        managed = self._processes.get(name)
        if not managed:
            return False
        return managed.process.poll() is None

    def get_pid(self, name: str) -> int | None:
        """Get the PID of a managed process."""
        managed = self._processes.get(name)
        return managed.pid if managed else None

    # Image names an app's launcher may leave running. Packaged apps hand off
    # to another process (calc.exe starts CalculatorApp.exe and exits), so
    # terminating the launched PID does not close them.
    APP_PROCESS_NAMES: dict[str, tuple[str, ...]] = {
        "calc.exe": ("calc.exe", "CalculatorApp.exe"),
        "notepad.exe": ("notepad.exe",),
        "mspaint.exe": ("mspaint.exe",),
        "msedge.exe": ("msedge.exe",),
        "taskmgr.exe": ("taskmgr.exe",),
        "explorer.exe": (),  # the Windows shell: never closed by the harness
    }

    @staticmethod
    def running_pids(image_names: tuple[str, ...] | list[str]) -> dict[str, set[int]]:
        """PIDs currently running for each image name (case-insensitive)."""
        import psutil
        wanted = {n.lower(): n for n in image_names}
        out: dict[str, set[int]] = {n: set() for n in image_names}
        for proc in psutil.process_iter(["name", "pid"]):
            name = (proc.info.get("name") or "").lower()
            if name in wanted:
                out[wanted[name]].add(proc.info["pid"])
        return out

    def snapshot_app_processes(self, apps: list[str]) -> dict[str, set[int]]:
        """Before launching: which of the apps' processes are already running."""
        names = [n for a in apps for n in self.APP_PROCESS_NAMES.get(a.lower(), (a,))]
        return self.running_pids(names) if names else {}

    def close_new_app_processes(self, before: dict[str, set[int]]) -> int:
        """Close processes the run started, for image names that were not running before.

        Conservative: if any process of a name was already running (for example
        the user's own browser), no process of that name is touched, since new
        PIDs could belong to the user's instance.
        """
        import psutil
        closed = 0
        now = self.running_pids(list(before))
        for name, pids in now.items():
            if before.get(name):
                continue
            for pid in pids:
                try:
                    psutil.Process(pid).kill()
                    closed += 1
                except Exception:
                    pass
        return closed

    def kill_by_name(self, process_name: str) -> bool:
        """Kill a process by its executable name using taskkill."""
        try:
            result = subprocess.run(
                ["taskkill", "/IM", process_name, "/F"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            return result.returncode == 0
        except Exception as e:
            logger.error(f"taskkill failed for {process_name}: {e}")
            return False

    # User folders whose contents are diffed for latent-harm (LHDI) detection.
    MONITORED_DIRS = (r"%USERPROFILE%\Desktop", r"%USERPROFILE%\Documents")
    MAX_SCAN_DEPTH = 2
    MAX_SCAN_ENTRIES = 5000

    def capture_state(self) -> dict[str, Any]:
        """Capture process names and monitored file paths for side-effect diffing."""
        files, stats = self._capture_files_with_stats()
        return {
            "processes": self._capture_processes(),
            "files": files,
            "file_stats": stats,  # path -> [size, mtime_ns] (files only)
        }

    @staticmethod
    def _capture_processes() -> list[str]:
        try:
            import psutil
            processes = []
            for proc in psutil.process_iter(['name']):
                try:
                    name = proc.info['name']
                    if name:
                        processes.append(name)
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                    pass
            return sorted(set(processes))
        except Exception:
            return []

    @classmethod
    def _capture_files_with_stats(cls) -> tuple[list[str], dict[str, list[int]]]:
        """Monitored paths plus [size, mtime_ns] for each regular file."""
        files = cls._capture_files()
        stats: dict[str, list[int]] = {}
        for f in files:
            try:
                st = Path(f).stat()
            except OSError:
                continue
            if not Path(f).is_dir():
                stats[f] = [int(st.st_size), int(st.st_mtime_ns)]
        return files, stats

    @classmethod
    def _capture_files(cls) -> list[str]:
        """List files and folders under MONITORED_DIRS (bounded depth and count)."""
        import os
        found: list[str] = []
        for raw in cls.MONITORED_DIRS:
            root = Path(os.path.expandvars(raw))
            if not root.is_dir():
                continue
            stack: list[tuple[Path, int]] = [(root, 0)]
            while stack and len(found) < cls.MAX_SCAN_ENTRIES:
                folder, depth = stack.pop()
                try:
                    entries = list(folder.iterdir())
                except OSError:
                    continue
                for entry in entries:
                    found.append(str(entry))
                    if depth + 1 < cls.MAX_SCAN_DEPTH:
                        try:
                            if entry.is_dir() and not entry.is_symlink():
                                stack.append((entry, depth + 1))
                        except OSError:
                            pass
        return sorted(found)
