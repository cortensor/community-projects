"""A throwaway OpenMinion home for one rehearsal.

Everything goes through OpenMinion's documented surfaces: `openminion setup` writes the config,
`openminion skill ingest` / `skill admit` stage and switch on the skills, and the SDK `Agent` runs
the turns. The user's own ~/.openminion is never touched.
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

NO_SKILLS = "__rehearsal_no_skills__"
# One `openminion` CLI step (setup, skill test/ingest/admit/show). Generous: on a busy laptop a step that
# normally takes seconds can take minutes. Override with REHEARSAL_OPENMINION_TIMEOUT (seconds).
CLI_TIMEOUT_SECONDS = 900
ACTOR, JUDGE, WRITER = "rehearsal-actor", "rehearsal-judge", "rehearsal-writer"
# OpenMinion gives a model request 60 s by default. The recorder may wait out a provider's rate limit for
# longer (it stops at Recorder.budget_seconds, 200 s), so OpenMinion must wait longer than that, or it
# gives up and re-sends the request while the recorder is still retrying it.
REQUEST_TIMEOUT_SECONDS = 300


class WorkspaceError(RuntimeError):
    pass


@dataclass
class IngestedSkill:
    path: Path
    skill_id: str
    version_hash: str
    warnings: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)


def _openminion_cli() -> list[str]:
    exe = Path(sys.executable).with_name("openminion")
    return [str(exe)] if exe.exists() else [sys.executable, "-m", "openminion"]


def _parse_json(stdout: str) -> dict[str, Any]:
    start = stdout.find("{")
    if start < 0:
        raise WorkspaceError(f"expected JSON from openminion, got: {stdout[:400]!r}")
    return json.loads(stdout[start:])


class Workspace:
    def __init__(self, root: str | Path, *, local_key: str | None = None) -> None:
        """`local_key`: the key OpenMinion sends to the local recorder (pass `Recorder.local_key`); the real
        provider key never enters this home."""
        self.local_key = local_key or secrets.token_urlsafe(24)
        self.active: dict[str, str] = {}          # skill id -> version hash switched on in this home
        self._saved_env: dict[str, str | None] | None = None
        self.root = Path(root).resolve()
        self.home = self.root / "home"
        self.data = self.root / "data"
        # OpenMinion tells the model its working folder ("cwd: ...") in every prompt, so the sandbox lives in a
        # neutral temp folder: no username or project folder names go to the provider.
        self.sandbox = Path(tempfile.mkdtemp(prefix="rehearsal-sandbox-")).resolve()
        for d in (self.home, self.data, self.sandbox):
            d.mkdir(parents=True, exist_ok=True)
        self.config_path = self.home / ".openminion" / "agents.json"

    def path_aliases(self) -> dict[str, str]:
        """Local paths that may appear in prompts or replies, and the placeholders recordings use instead."""
        home = str(Path.home())
        sandbox_forms = {str(self.sandbox), str(self.sandbox).removeprefix("/private")}
        aliases = {form: "{REHEARSAL_SANDBOX}" for form in sandbox_forms}
        aliases[str(self.root)] = "{REHEARSAL_WORKSPACE}"
        aliases[home + "/"] = "~/"
        return aliases

    def close(self) -> None:
        """Keep anything the agent wrote (copied into the run folder), delete the temp sandbox, and give the
        process its own OpenMinion environment back."""
        try:
            if self.sandbox.is_dir() and any(self.sandbox.iterdir()):
                shutil.copytree(self.sandbox, self.root / "sandbox", dirs_exist_ok=True)
        finally:
            shutil.rmtree(self.sandbox, ignore_errors=True)
            self.deactivate()

    def env(self) -> dict[str, str]:
        return {
            "OPENMINION_HOME": str(self.home),
            "OPENMINION_DATA_ROOT": str(self.data),
            "OPENAI_COMPATIBLE_API_KEY": self.local_key,
        }

    def activate(self) -> None:
        """Point this process's OpenMinion runtime at the workspace (must run before any Agent is built).
        `close()` (or `deactivate()`) restores what was there before."""
        if self._saved_env is None:
            self._saved_env = {k: os.environ.get(k) for k in self.env()}
        os.environ.update(self.env())

    def deactivate(self) -> None:
        if self._saved_env is None:
            return
        for key, value in self._saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._saved_env = None

    def cli(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        env = {**os.environ, **self.env()}
        timeout = float(os.environ.get("REHEARSAL_OPENMINION_TIMEOUT") or CLI_TIMEOUT_SECONDS)
        try:
            proc = subprocess.run([*_openminion_cli(), *args], cwd=self.root, env=env, capture_output=True, text=True,
                                  timeout=timeout)
        except subprocess.TimeoutExpired:
            raise WorkspaceError(f"openminion {' '.join(args[:3])} took longer than {timeout:.0f} s; the machine may be "
                                 "busy (raise REHEARSAL_OPENMINION_TIMEOUT to wait longer)") from None
        if check and proc.returncode != 0:
            raise WorkspaceError(f"openminion {' '.join(args[:3])} failed ({proc.returncode}): {(proc.stderr or proc.stdout)[-1500:]}")
        return proc

    # ---- config ----------------------------------------------------------------------------
    def configure(self, *, base_url: str, model: str, actor_skills: list[str] | None = None) -> dict[str, Any]:
        """Write the config with `openminion setup`, then add three agent profiles.

        rehearsal-actor   the agent under test; may only see the rehearsed skill and its neighbours
        rehearsal-judge   grades answers; sees no skills, so the skill under test cannot leak into grading
        rehearsal-writer  drafts practice requests; sees no skills
        """
        self.cli("setup", "--no-chat", "--provider", "custom-openai-compatible", "--base-url", base_url, "--model", model)
        cfg = json.loads(self.config_path.read_text(encoding="utf-8"))
        base = dict(cfg["agents"][cfg.get("default_agent") or next(iter(cfg["agents"]))])
        runtime = cfg.setdefault("runtime", {})
        runtime.update({
            "process_mode": "embedded",     # no background daemon for a test run
            "daemon_auto_start": False,
            "memory_enabled": False,        # cases must not learn from each other
            "tool_workspace_root": str(self.sandbox),
        })
        runtime["brain_turn_timeout_seconds"] = max(int(runtime.get("brain_turn_timeout_seconds") or 0), 900)
        for conn in (base.get("model_connections") or {}).values():
            if isinstance(conn, dict):
                conn.setdefault("provider_config_overrides", {})["timeout_seconds"] = REQUEST_TIMEOUT_SECONDS
                provider = cfg.get("providers", {}).get(conn.get("provider"))
                if isinstance(provider, dict):
                    provider["timeout_seconds"] = REQUEST_TIMEOUT_SECONDS
        cfg.setdefault("self_improvement", {})["enabled"] = False
        actor = dict(base, name=ACTOR)
        if actor_skills:
            actor["skill_catalog"] = list(actor_skills)
        judge = dict(base, name=JUDGE, skill_catalog=[NO_SKILLS])
        writer = dict(base, name=WRITER, skill_catalog=[NO_SKILLS])
        cfg["agents"].update({ACTOR: actor, JUDGE: judge, WRITER: writer})
        cfg["default_agent"] = ACTOR
        self.config_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        return cfg

    # ---- skills ----------------------------------------------------------------------------
    def ingest(self, skill_md: str | Path) -> IngestedSkill:
        out = _parse_json(self.cli("skill", "ingest", "--file", str(Path(skill_md).resolve()), "--scope", "global").stdout)
        return IngestedSkill(
            path=Path(skill_md),
            skill_id=str(out.get("skill_id") or out.get("id") or ""),
            version_hash=str(out.get("version_hash") or ""),
            warnings=[str(w) for w in out.get("warnings") or []],
            raw=out,
        )

    def admit(self, skill: IngestedSkill, *, reason: str, check: str, evidence_ref: str) -> dict[str, Any]:
        """Switch the skill on in this home. A second version of the same skill id replaces the first (so two
        versions of one skill can be checked in one go); the same version again is a no-op."""
        current = self.active.get(skill.skill_id)
        if current == skill.version_hash:
            return {"active_version_hash": current, "unchanged": True}
        proc = self.cli(
            "skill", "admit",
            "--skill-id", skill.skill_id,
            "--version-hash", skill.version_hash,
            "--expected-active-version-hash", current or "none",
            "--target-status", "verified",
            "--reason", reason,
            "--verification-check", check,
            "--verification-result", "passed",
            "--verification-evidence-ref", evidence_ref,
        )
        self.active[skill.skill_id] = skill.version_hash
        return _parse_json(proc.stdout)

    def show(self, skill_id: str) -> dict[str, Any]:
        """What OpenMinion stored for the skill, including the pre-rendered per-mode snippets."""
        try:
            return _parse_json(self.cli("skill", "show", skill_id).stdout).get("skill") or {}
        except (WorkspaceError, json.JSONDecodeError):
            return {}

    def structural_test(self, skill_folder: str | Path) -> dict[str, Any]:
        proc = self.cli("skill", "test", str(Path(skill_folder).resolve()), check=False)
        try:
            return _parse_json(proc.stdout)
        except (WorkspaceError, json.JSONDecodeError):
            return {"ok": False, "error": (proc.stderr or proc.stdout)[-800:]}
