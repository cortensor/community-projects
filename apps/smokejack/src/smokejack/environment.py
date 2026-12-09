"""Facts about the machine and the target, for the report header and issue drafts."""

from __future__ import annotations

import platform
import subprocess
import sys
from importlib import metadata
from pathlib import Path


def package_version(name: str) -> str:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return "not installed"


def git_head(repo: Path) -> str:
    try:
        out = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def collect(repo: Path, provider_note: str = "") -> dict[str, str]:
    return {
        "openminion": package_version("openminion"),
        "smokejack": package_version("smokejack"),
        "python": platform.python_version(),
        "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "interpreter": Path(sys.executable).name,
        "target_commit": git_head(repo),
        "provider": provider_note,
    }
