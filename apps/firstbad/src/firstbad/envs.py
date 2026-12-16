"""One throwaway virtual environment per release, cached between runs."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

MARKER = ".firstbad-ready"


class InstallError(Exception):
    pass


def cache_root() -> Path:
    override = os.environ.get("FIRSTBAD_CACHE")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return base / "firstbad" / "cache"
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "firstbad"


def venv_python(venv: Path) -> Path:
    if sys.platform == "win32":
        return venv / "Scripts" / "python.exe"
    return venv / "bin" / "python"


def _short(text: str, limit: int = 300) -> str:
    lines = [line for line in text.strip().splitlines() if line.strip()]
    return (lines[-1] if lines else "")[:limit]


class EnvManager:
    """Creates and reuses an isolated environment for each release."""

    def __init__(
        self,
        package: str,
        *,
        extra_requirements: list[str] | None = None,
        root: Path | None = None,
        python: str | None = None,
        use_uv: bool | None = None,
        timeout: float = 900,
    ) -> None:
        self.package = package
        self.extra = list(extra_requirements or [])
        self.root = (root or cache_root()) / "envs"
        self.python = python or sys.executable
        self.uv = shutil.which("uv") if use_uv in (None, True) else None
        self.timeout = timeout

    def _dir(self, version: str) -> Path:
        key = hashlib.sha256(
            "|".join([self.package, version, self.python, *sorted(self.extra)]).encode()
        ).hexdigest()[:10]
        safe = self.package.replace("/", "_")
        return self.root / f"{safe}-{version}-{key}"

    def _run(self, cmd: list[str]) -> None:
        try:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, timeout=self.timeout, check=False
            )
        except subprocess.TimeoutExpired as exc:
            raise InstallError(f"install timed out after {self.timeout:.0f}s") from exc
        if proc.returncode != 0:
            raise InstallError(_short(proc.stderr or proc.stdout) or f"exit {proc.returncode}")

    def ensure(self, version: str) -> Path:
        """Return the python of a ready environment with package==version installed."""
        venv = self._dir(version)
        py = venv_python(venv)
        if (venv / MARKER).exists() and py.exists():
            return py
        if venv.exists():
            shutil.rmtree(venv, ignore_errors=True)
        venv.parent.mkdir(parents=True, exist_ok=True)
        requirement = f"{self.package}=={version}"
        try:
            if self.uv:
                self._run([self.uv, "venv", "--quiet", "--python", self.python, str(venv)])
                self._run(
                    [
                        self.uv,
                        "pip",
                        "install",
                        "--quiet",
                        "--python",
                        str(py),
                        requirement,
                        *self.extra,
                    ]
                )
            else:
                self._run([self.python, "-m", "venv", str(venv)])
                self._run(
                    [
                        str(py),
                        "-m",
                        "pip",
                        "install",
                        "--quiet",
                        "--disable-pip-version-check",
                        requirement,
                        *self.extra,
                    ]
                )
        except InstallError:
            shutil.rmtree(venv, ignore_errors=True)
            raise
        (venv / MARKER).write_text(requirement + "\n", encoding="utf-8")
        return py
