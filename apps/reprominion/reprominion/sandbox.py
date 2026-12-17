"""Isolated-ish sandbox: cached per-version venv, static script guard, timed run."""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .models import RunResult

# Static guard: best-effort rejection of scripts that reach outside the sandbox.
# This is NOT a security boundary -- it keeps a model-authored repro honest and
# local (no network, no subprocess, no host paths).
_DENY: list[tuple[str, re.Pattern[str]]] = [
    ("network module import", re.compile(r"\b(?:socket|urllib|requests|httpx|aiohttp|ftplib|smtplib|telnetlib|paramiko)\b")),
    ("subprocess/os shell execution", re.compile(r"\b(?:subprocess|os\.system|os\.popen|os\.exec[lv]|pty\.spawn)\b")),
    ("dynamic code execution", re.compile(r"\b(?:eval|exec|compile|__import__)\s*\(")),
    ("destructive filesystem call", re.compile(r"\b(?:shutil\.rmtree|os\.rmdir|os\.remove|os\.unlink|Path\([^)]*\)\.unlink)\b")),
    ("reference to a host path", re.compile(r"""["'](?:/(?:etc|home|root|usr|var|opt|proc|sys|dev|boot|bin|sbin|lib|srv|mnt|media)[^"']*|~[^"']*)["']""")),
    ("reference to the host path home shortcut", re.compile(r"Path\.home\s*\(|os\.path\.expanduser\s*\(")),
    ("trivial always-fail assertion", re.compile(r"\bassert\s+(?:False|0)\b")),
]

SECRET_ENV_PATTERN = re.compile(
    r"(?:TOKEN|KEY|SECRET|PASSWORD|PASSWD|CREDENTIAL|AUTH|COOKIE|SESSION)", re.I
)

INSTALL_TIMEOUT_S = 900.0
VENV_TIMEOUT_S = 180.0


class SandboxError(RuntimeError):
    """Install or environment error. Maps to an INCONCLUSIVE verdict."""


def validate_script(script: str) -> list[str]:
    """Return a list of static-guard violations (empty list means allowed)."""

    violations: list[str] = []
    for reason, pattern in _DENY:
        match = pattern.search(script)
        if match:
            violations.append(f"{reason}: matched {match.group(0)!r}")
    return violations


def scrubbed_env(sandbox_dir: Path, base: dict[str, str] | None = None) -> dict[str, str]:
    """Copy the environment without secrets and point runtime state at the sandbox."""

    source = dict(os.environ if base is None else base)
    env = {
        key: value
        for key, value in source.items()
        if not SECRET_ENV_PATTERN.search(key)
    }
    om_home = sandbox_dir / "om-home"
    om_home.mkdir(parents=True, exist_ok=True)
    env["OPENMINION_HOME"] = str(om_home)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONHASHSEED"] = "0"
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONSTARTUP", None)
    return env


def script_sha256(script: str) -> str:
    return hashlib.sha256(script.encode("utf-8")).hexdigest()


@dataclass
class SandboxPaths:
    root: Path
    python: Path


class Sandbox:
    """Runs a repro script in a per-attempt directory with a pinned package env."""

    def __init__(
        self,
        sandbox_root: Path,
        env_cache: Path,
        *,
        python_override: str | None = None,
        driver_python: str | None = None,
    ) -> None:
        self.sandbox_root = Path(sandbox_root).resolve()
        self.env_cache = Path(env_cache).resolve()
        self.python_override = python_override or os.environ.get(
            "REPROMINION_SANDBOX_PYTHON"
        )
        self.driver_python = driver_python or sys.executable
        self.last_env_cached = False
        self.last_env_sort_key: str = ""

    # ------------------------------------------------------------------ env
    def env_dir_name(self, package: str, version: str) -> str:
        safe_pkg = re.sub(r"[^A-Za-z0-9_.-]", "_", package)
        safe_ver = re.sub(r"[^A-Za-z0-9_.+-]", "_", version)
        return f"{safe_pkg}-{safe_ver}"

    def ensure_env(self, package: str, version: str) -> Path:
        """Create or reuse a venv with ``package==version``; return its python."""

        if self.python_override:
            self.last_env_cached = True
            self.last_env_sort_key = str(Path(self.python_override))
            return Path(self.python_override)

        env_dir = self.env_cache / self.env_dir_name(package, version)
        python = env_dir / "bin" / "python"
        if python.exists() and self._installed_version(python, package) == version:
            self.last_env_cached = True
            return python
        if env_dir.exists():
            # Broken/partial cache: recreate from scratch.
            self._remove_tree(env_dir)
        self.env_cache.mkdir(parents=True, exist_ok=True)
        try:
            created = subprocess.run(
                [self.driver_python, "-m", "venv", str(env_dir)],
                capture_output=True,
                text=True,
                timeout=VENV_TIMEOUT_S,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise SandboxError(f"venv creation failed: {exc}") from exc
        if created.returncode != 0:
            raise SandboxError(
                "venv creation failed: "
                f"{(created.stderr or created.stdout or '').strip()[-400:]}"
            )
        try:
            installed = subprocess.run(
                [
                    str(python),
                    "-m",
                    "pip",
                    "install",
                    "--disable-pip-version-check",
                    "-q",
                    f"{package}=={version}",
                ],
                capture_output=True,
                text=True,
                timeout=INSTALL_TIMEOUT_S,
            )
        except subprocess.TimeoutExpired as exc:
            raise SandboxError(
                f"pip install {package}=={version} timed out after {INSTALL_TIMEOUT_S:.0f}s"
            ) from exc
        if installed.returncode != 0:
            tail = ((installed.stderr or "") + (installed.stdout or "")).strip()[-500:]
            raise SandboxError(f"pip install {package}=={version} failed: {tail}")
        found = self._installed_version(python, package)
        if found != version:
            raise SandboxError(
                f"after install, sandbox reports {package}=={found!r}, expected {version!r}"
            )
        self.last_env_cached = False
        self.last_env_sort_key = str(env_dir)
        return python

    def _installed_version(self, python: Path, package: str) -> str | None:
        code = (
            "import importlib.metadata as m, sys\n"
            "try:\n"
            "    print(m.version(sys.argv[1]))\n"
            "except Exception:\n"
            "    print('')\n"
        )
        try:
            out = subprocess.run(
                [str(python), "-c", code, package],
                capture_output=True,
                text=True,
                timeout=60,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        return (out.stdout or "").strip() or None

    @staticmethod
    def _remove_tree(path: Path) -> None:
        import shutil

        shutil.rmtree(path, ignore_errors=True)

    # ------------------------------------------------------------------ run
    def attempt_dir(self, issue_key: str, attempt: int) -> Path:
        return self.sandbox_root / issue_key / f"attempt-{attempt}"

    def run_script(
        self,
        python: str | Path,
        sandbox_dir: Path,
        script: str,
        timeout_s: float,
        log_path: Path | None = None,
    ) -> RunResult:
        """Write ``repro.py`` into ``sandbox_dir`` and execute it with a timeout."""

        sandbox_dir = Path(sandbox_dir)
        sandbox_dir.mkdir(parents=True, exist_ok=True)
        script_path = sandbox_dir / "repro.py"
        script_path.write_text(script, encoding="utf-8")
        env = scrubbed_env(sandbox_dir)
        started = time.monotonic()
        timed_out = False
        exit_code: int | None = None
        stdout = ""
        stderr = ""
        try:
            proc = subprocess.run(
                [str(python), str(script_path)],
                cwd=str(sandbox_dir),
                env=env,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=timeout_s,
            )
            exit_code = proc.returncode
            stdout = proc.stdout or ""
            stderr = proc.stderr or ""
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            stdout = _as_text(exc.stdout)
            stderr = _as_text(exc.stderr)
            exit_code = None
        except OSError as exc:
            stderr = f"sandbox failed to launch the script: {exc}"
            exit_code = None
        duration = round(time.monotonic() - started, 3)
        result = RunResult(
            exit_code=exit_code,
            stdout=stdout,
            stderr=stderr,
            timed_out=timed_out,
            duration_s=duration,
            script_sha256=script_sha256(script),
            timed_out_after_s=float(timeout_s) if timed_out else None,
        )
        if log_path is not None:
            write_run_log(log_path, python=str(python), sandbox_dir=str(sandbox_dir), result=result)
        return result


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def format_run_log(result: RunResult, *, python: str = "", sandbox_dir: str = "") -> str:
    lines = []
    if python:
        lines.append(f"$ {python} repro.py")
    if sandbox_dir:
        lines.append(f"# cwd={sandbox_dir}")
    lines.append(
        f"# exit_code={result.exit_code} timed_out={result.timed_out} "
        f"duration_s={result.duration_s} sha256={result.script_sha256[:16]}"
    )
    lines.append("--- stdout ---")
    lines.append(result.stdout.rstrip("\n"))
    lines.append("--- stderr ---")
    lines.append(result.stderr.rstrip("\n"))
    return "\n".join(lines) + "\n"


def write_run_log(path: Path, *, python: str, sandbox_dir: str, result: RunResult) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        format_run_log(result, python=python, sandbox_dir=sandbox_dir),
        encoding="utf-8",
    )
