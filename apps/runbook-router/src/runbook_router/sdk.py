"""Thin, honest wrapper around the ``openminion`` CLI (0.1.25).

Everything the app knows about skills comes through these calls:

* ``skill ingest --file`` -> ``skill_id`` + ``version_hash``
* ``skill admit``        -> activate that version (ingest alone leaves a draft)
* ``skill list --json``  -> active catalog (and, sadly, no content digest)
* ``skill show``         -> the stored body of one version
* ``skill refresh``      -> re-read the source file

The wrapper keeps the runtime isolated in a project-local home so a demo never
touches the operator's own skill store, and it normalises the JSON envelopes
(``{"ok": false, "error": {...}}``) into exceptions.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
from typing import Any


class SDKError(RuntimeError):
    def __init__(self, message: str, *, code: str = "SDK_ERROR", details: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.details = details


def find_openminion() -> str:
    """Locate the CLI: explicit env, then PATH, then the project venv."""

    explicit = os.environ.get("RR_OPENMINION", "").strip()
    if explicit:
        return explicit
    found = shutil.which("openminion")
    if found:
        return found
    for candidate in (
        Path.cwd() / ".venv" / "bin" / "openminion",
        Path.cwd().parent / "cortensor-venv" / "bin" / "openminion",
        Path.home() / ".local" / "bin" / "openminion",
    ):
        if candidate.is_file():
            return str(candidate)
    return "openminion"


class SkillSDK:
    """A CLI session against one isolated OpenMinion home."""

    def __init__(self, home: str | Path, *, binary: str | None = None, timeout: float = 180.0) -> None:
        self.home = Path(home).resolve()
        self.binary = binary or find_openminion()
        self.timeout = timeout
        self.home.mkdir(parents=True, exist_ok=True)
        (self.home / ".home").mkdir(parents=True, exist_ok=True)

    # -- process plumbing ------------------------------------------------
    @property
    def env(self) -> dict[str, str]:
        env = dict(os.environ)
        env["OPENMINION_HOME"] = str(self.home / ".om")
        env["HOME"] = str(self.home / ".home")
        # The CLI asks the OS for the operator id; containers often lack a
        # passwd entry for the current uid, so give getuser() something to read.
        env.setdefault("USER", "runbook-router")
        env.setdefault("LOGNAME", env["USER"])
        env["NO_COLOR"] = "1"
        return env

    def run(self, *args: str, check: bool = True) -> dict[str, Any]:
        command = [self.binary, *args]
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=self.timeout,
                env=self.env,
                cwd=str(self.home),
            )
        except FileNotFoundError as exc:
            raise SDKError(
                f"openminion CLI not found ({self.binary}); install openminion==0.1.25 or set RR_OPENMINION",
                code="CLI_NOT_FOUND",
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise SDKError(f"openminion {' '.join(args)} timed out", code="TIMEOUT") from exc

        raw = (completed.stdout or "").strip()
        payload: dict[str, Any] = {}
        if raw:
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                payload = {"ok": completed.returncode == 0, "text": raw}
        if payload.get("ok") is False:
            error = payload.get("error") or {}
            raise SDKError(
                str(error.get("message") or "openminion call failed"),
                code=str(error.get("code") or "SDK_ERROR"),
                details=error.get("details"),
            )
        if check and completed.returncode != 0:
            raise SDKError(
                f"openminion {' '.join(args)} exited {completed.returncode}: {(completed.stderr or raw)[:400]}",
                code="NONZERO_EXIT",
            )
        payload.setdefault("ok", completed.returncode == 0)
        return payload

    # -- config ----------------------------------------------------------
    def ensure_config(self, *, base_url: str, model: str = "fixture-model", provider: str = "openai") -> Path:
        """Point the default agent at ``base_url`` (normally the capture proxy)."""

        config_path = self.home / ".om" / ".openminion" / "agents.json"
        if not config_path.is_file():
            self.run("config", "init")
        data = json.loads(config_path.read_text(encoding="utf-8"))
        agent_key = "openminion"
        agent = data.setdefault("agents", {}).setdefault(agent_key, {"name": agent_key})
        agent["provider"] = provider
        providers = data.setdefault("providers", {})
        openai = providers.setdefault("openai", {})
        openai["base_url"] = base_url
        openai["api_key"] = openai.get("api_key") or "fixture"
        openai["model"] = model
        openai["temperature"] = 0.0
        config_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return config_path

    # -- skills ----------------------------------------------------------
    def ingest(self, path: str | Path, *, scope: str = "global") -> dict[str, Any]:
        return self.run("skill", "ingest", "--file", str(path), "--scope", scope)

    def admit(
        self,
        skill_id: str,
        version_hash: str,
        *,
        expected_active: str = "none",
        target_status: str = "verified",
        reason: str = "runbook-router ingest",
    ) -> dict[str, Any]:
        return self.run(
            "skill",
            "admit",
            "--skill-id",
            skill_id,
            "--version-hash",
            version_hash,
            "--expected-active-version-hash",
            expected_active,
            "--target-status",
            target_status,
            "--reason",
            reason,
        )

    def list_skills(self) -> list[dict[str, Any]]:
        payload = self.run("skill", "list", "--json")
        return list(payload.get("skills") or [])

    def pending(self) -> list[dict[str, Any]]:
        payload = self.run("skill", "list", "--json")
        return list(payload.get("pending_versions") or [])

    def show(self, skill_id: str, *, version: str | None = None) -> dict[str, Any]:
        args = ["skill", "show", skill_id]
        if version:
            args.extend(["--version", version])
        return self.run(*args)

    def refresh(self, skill_id: str, *, version: str | None = None) -> dict[str, Any]:
        args = ["skill", "refresh", skill_id]
        if version:
            args.extend(["--version", version])
        return self.run(*args)

    def remove(self, skill_id: str) -> dict[str, Any]:
        return self.run("skill", "remove", skill_id)
