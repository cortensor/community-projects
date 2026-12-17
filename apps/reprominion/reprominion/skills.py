"""Install the bundled issue-reproduction skill into the local OpenMinion store."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

SKILL_ID = "issue-reproduction"
SKILL_RELPATH = Path(".agents") / "skills" / SKILL_ID / "SKILL.md"


def skill_file(workspace: str | Path) -> Path:
    return Path(workspace).resolve() / SKILL_RELPATH


def _openminion_exe() -> str:
    found = shutil.which("openminion")
    if found:
        return found
    candidate = Path(sys.executable).parent / "openminion"
    if candidate.exists():
        return str(candidate)
    raise RuntimeError("openminion CLI not found on PATH or next to this interpreter")


def _parse_json(stdout: str) -> dict[str, Any]:
    text = stdout or ""
    start = text.find("{")
    if start < 0:
        raise RuntimeError(f"no JSON object in CLI output: {text[:300]!r}")
    return json.loads(text[start:])


def _run(args: list[str], env: dict[str, str], timeout: float = 120.0) -> dict[str, Any]:
    proc = subprocess.run(
        [_openminion_exe(), *args],
        capture_output=True,
        text=True,
        env=env,
        timeout=timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"openminion {' '.join(args[:3])} failed (exit {proc.returncode}): "
            f"{(proc.stderr or proc.stdout or '').strip()[-500:]}"
        )
    return _parse_json(proc.stdout)


def install_skill(
    workspace: str | Path,
    *,
    agent_id: str = "openminion",
    openminion_home: str | Path | None = None,
) -> dict[str, Any]:
    """Ingest + admit the bundled SKILL.md (idempotent).

    Returns a small dict with the skill_id, active version hash, whether a new
    admission happened, and the ingest warnings.
    """

    path = skill_file(workspace)
    if not path.exists():
        raise FileNotFoundError(f"skill file missing: {path}")
    env = os.environ.copy()
    if openminion_home:
        env["OPENMINION_HOME"] = str(openminion_home)
    if not env.get("OPENMINION_HOME"):
        default_home = Path(workspace).resolve() / ".om-home"
        if (default_home / ".openminion" / "agents.json").exists():
            env["OPENMINION_HOME"] = str(default_home)

    ingest = _run(
        [
            "skill",
            "ingest",
            "--file",
            str(path),
            "--name",
            SKILL_ID,
            "--scope",
            "agent",
            "--agent-id",
            agent_id,
            "--trust",
            "trusted_local",
        ],
        env,
    )
    version_hash = str(ingest.get("version_hash") or "")
    warnings = list(ingest.get("warnings") or [])

    listing = _run(["skill", "list", "--agent-id", agent_id, "--json"], env)
    current = None
    for row in listing.get("skills") or []:
        if row.get("skill_id") == SKILL_ID:
            current = row
            break
    if (
        current
        and current.get("version_hash") == version_hash
        and current.get("status") == "verified"
    ):
        return {
            "skill_id": SKILL_ID,
            "version_hash": version_hash,
            "already_admitted": True,
            "warnings": warnings,
        }

    admit_args = [
        "skill",
        "admit",
        "--skill-id",
        SKILL_ID,
        "--version-hash",
        version_hash,
        "--expected-active-version-hash",
        str(current.get("version_hash")) if current else "none",
        "--target-status",
        "verified",
        "--reason",
        "ReproMinion issue-reproduction procedure",
    ]
    admitted = _run(admit_args, env)
    return {
        "skill_id": SKILL_ID,
        "version_hash": admitted.get("active_version_hash") or version_hash,
        "previous_version_hash": admitted.get("previous_active_version_hash"),
        "already_admitted": False,
        "warnings": warnings,
        "admission_state": admitted.get("admission_state"),
    }


def skill_store_summary(workspace: str | Path) -> dict[str, Any]:
    """Read back the stored skill row (proof it is active for the agent)."""

    env = os.environ.copy()
    if not env.get("OPENMINION_HOME"):
        default_home = Path(workspace).resolve() / ".om-home"
        if (default_home / ".openminion" / "agents.json").exists():
            env["OPENMINION_HOME"] = str(default_home)
    listing = _run(["skill", "list", "--agent-id", "openminion", "--json"], env)
    for row in listing.get("skills") or []:
        if row.get("skill_id") == SKILL_ID:
            return {
                "skill_id": row.get("skill_id"),
                "status": row.get("status"),
                "version_hash": row.get("version_hash"),
                "scope": row.get("scope"),
                "agent_id": row.get("agent_id"),
                "tags": row.get("tags"),
            }
    return {}


def parse_hash_from_text(text: str) -> str:
    """Fallback helper for CLI output variants (64-hex version hash)."""

    match = re.search(r"\b[0-9a-f]{64}\b", text)
    return match.group(0) if match else ""
