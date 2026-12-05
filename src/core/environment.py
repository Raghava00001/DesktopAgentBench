"""
Environment fingerprint recorded with every session.

Desktop-agent results depend on the Windows build, resolution, DPI, hardware,
harness version and configuration, so these are written into metrics.json
(`environment`) and report.md. Every probe is best effort: a failure records
None instead of aborting the run.
"""

from __future__ import annotations

import hashlib
import json
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[2]


def _try(fn, default=None):
    try:
        return fn()
    except Exception:
        return default


def _git(*args: str) -> str | None:
    out = subprocess.run(["git", *args], cwd=_REPO, capture_output=True, text=True, timeout=5)
    return out.stdout.strip() if out.returncode == 0 else None


def _windows_build() -> str | None:
    import winreg
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                        r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as k:
        name = winreg.QueryValueEx(k, "ProductName")[0]
        display = _try(lambda: winreg.QueryValueEx(k, "DisplayVersion")[0], "")
        build = winreg.QueryValueEx(k, "CurrentBuildNumber")[0]
        ubr = _try(lambda: winreg.QueryValueEx(k, "UBR")[0], 0)
    if int(build) >= 22000:  # Windows 11 still reports "Windows 10" in ProductName
        name = name.replace("Windows 10", "Windows 11")
    return f"{name} {display} (build {build}.{ubr})".replace("  ", " ")


def _screen() -> dict[str, Any] | None:
    """Physical primary-monitor resolution and display scaling, without changing
    this process's DPI awareness (GetSystemMetrics alone is DPI-virtualised)."""
    import ctypes
    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    hdc = user32.GetDC(0)
    try:
        phys_w = gdi32.GetDeviceCaps(hdc, 118)  # DESKTOPHORZRES
        phys_h = gdi32.GetDeviceCaps(hdc, 117)  # DESKTOPVERTRES
    finally:
        user32.ReleaseDC(0, hdc)
    logical_w = user32.GetSystemMetrics(0)
    scale = round(phys_w / logical_w * 100) if logical_w else None
    return {"width": int(phys_w), "height": int(phys_h), "scale_pct": scale}


def _memory_gb() -> float | None:
    import psutil
    return round(psutil.virtual_memory().total / 2**30, 1)


def _profile_contents(config: Any) -> dict[str, Any]:
    """Parsed contents of the clean profile and every configured chaos profile."""
    import yaml
    from pathlib import Path

    prof_dir = getattr(config, "chaos_profiles_dir", None)
    if prof_dir is None:
        return {}
    names = ["clean", *(getattr(config, "chaos_profiles", None) or [])]
    out: dict[str, Any] = {}
    for name in dict.fromkeys(names):
        path = Path(prof_dir) / f"{name}.yaml"
        if path.is_file():
            out[name] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return out


def config_hash(config: Any) -> str | None:
    """Stable SHA-256 (first 16 hex chars) of the benchmark configuration."""
    data = config.model_dump(mode="json") if hasattr(config, "model_dump") else dict(config)
    for k in ("tasks_dir", "results_dir", "chaos_profiles_dir"):  # machine-specific paths
        data.pop(k, None)
    # The profile *names* are in the config, but their settings live in YAML files.
    # Hash the parsed contents too, so two sessions with differently configured
    # profiles of the same name do not share a hash.
    data["_chaos_profile_contents"] = _profile_contents(config)
    blob = json.dumps(data, sort_keys=True, default=str).encode()
    return hashlib.sha256(blob).hexdigest()[:16]


def capture_environment(config: Any = None, agent: Any = None) -> dict[str, Any]:
    """Collect the session fingerprint. Never raises."""
    git_commit = _try(lambda: _git("rev-parse", "HEAD"))
    dirty = _try(lambda: bool(_git("status", "--porcelain", "--untracked-files=no")))
    return {
        "os": _try(_windows_build) or _try(platform.platform),
        "machine": _try(platform.machine),
        "cpu": _try(platform.processor),
        "cpu_count": _try(lambda: __import__("os").cpu_count()),
        "memory_gb": _try(_memory_gb),
        "screen": _try(_screen),
        "python": sys.version.split()[0],
        "harness_git_commit": git_commit,
        "harness_git_dirty": dirty,
        "config_hash": _try(lambda: config_hash(config)) if config is not None else None,
        "base_seed": getattr(config, "base_seed", None),
        "chaos_trigger_mode": getattr(config, "chaos_trigger_mode", None),
        "chaos_trigger_steps": getattr(config, "chaos_trigger_steps", None),
        "min_step_interval_seconds": getattr(config, "min_step_interval_seconds", None),
        "agent": _try(lambda: agent.get_metadata()) if agent is not None else None,
    }
