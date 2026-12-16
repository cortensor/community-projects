"""Turn-local tools. Filesystem authority comes from the caller, never the model."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from openminion import tool

from minionprobe.inspector import (
    inspect_config_file,
    inspect_environment,
    inspect_openminion_project,
    inspect_project_databases,
    inspect_project_traces,
)
from minionprobe.models import PatchProposal


def read_tools(root: Path, invoked: list[str]) -> list[Callable]:
    """Expose zero-argument tools pinned to the operator-selected root."""
    root = root.resolve()

    @tool(min_scope="READ_ONLY", idempotent=True)
    def inspect_project_config() -> str:
        """Inspect the selected project's configuration and list audit finding codes."""
        report = inspect_openminion_project(root)
        invoked.append("inspect_project_config")
        return json.dumps(
            {
                "status": report.overall_status,
                "top_issues": [f.code for f in report.findings],
                "provider": report.active_provider,
                "findings": [
                    {"code": f.code, "severity": f.severity, "field": f.field_path}
                    for f in report.findings[:10]
                ],
                "total_findings": len(report.findings),
            }
        )

    @tool(min_scope="READ_ONLY", idempotent=True)
    def inspect_sqlite_databases() -> str:
        """Check integrity and counts on private snapshots of the selected project's databases."""
        dbs = inspect_project_databases(root)
        invoked.append("inspect_sqlite_databases")
        return json.dumps(
            {
                "database_count": len(dbs),
                "checked": sum(not d.skipped for d in dbs),
                "skipped": sum(d.skipped for d in dbs),
                "errors": sum(not d.skipped and not d.integrity_ok for d in dbs),
                "tables": sum(len(d.tables) for d in dbs),
            }
        )

    @tool(min_scope="READ_ONLY", idempotent=True)
    def inspect_run_traces() -> str:
        """Count recorded errors and malformed lines for the selected project."""
        summary = inspect_project_traces(root)
        invoked.append("inspect_run_traces")
        return summary.model_dump_json(exclude={"sample_files"})

    @tool(min_scope="READ_ONLY", idempotent=True)
    def inspect_runtime_environment() -> str:
        """Check Python and SDK version compatibility."""
        info = inspect_environment()
        invoked.append("inspect_runtime_environment")
        return info.model_dump_json()

    return [
        inspect_project_config,
        inspect_sqlite_databases,
        inspect_run_traces,
        inspect_runtime_environment,
    ]


def merge(base: dict, updates: dict) -> dict:
    merged = dict(base)
    for key, value in updates.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            value = merge(merged[key], value)
        merged[key] = value
    return merged


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def checked_original(proposal: PatchProposal) -> bytes:
    target = Path(proposal.target_path)
    root = Path(proposal.target_root)
    if (
        target not in (root / ".openminion/agents.json", root / "agents.json")
        or target.resolve(strict=True) != target
        or not target.is_file()
    ):
        raise ValueError("Configuration path changed or is a symlink")
    data = target.read_bytes()
    if digest(data) != proposal.original_sha256:
        raise ValueError("Configuration changed since diagnosis")
    return data


def prepare_patch(proposal: PatchProposal) -> bytes:
    original = json.loads(checked_original(proposal))
    updated = merge(original, proposal.patch_updates)
    if updated == original:
        raise ValueError("Patch makes no change")
    content = (json.dumps(updated, indent=2, allow_nan=False) + "\n").encode()
    valid, _, _, findings, _ = inspect_config_file(Path(proposal.target_path), content=content)
    if not valid or findings:
        raise ValueError("Patch cannot resolve config findings: " + ", ".join(f.code for f in findings))
    return content


def commit_patch(proposal: PatchProposal, content: bytes) -> Path:
    target = Path(proposal.target_path)
    original = checked_original(proposal)
    if prepare_patch(proposal) != content:
        raise ValueError("Patch payload changed")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    with tempfile.NamedTemporaryFile(
        dir=target.parent, prefix=f"{target.name}.{stamp}.", suffix=".bak", delete=False
    ) as backup:
        backup.write(original)
        backup.flush()
        os.fsync(backup.fileno())
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(content)
            out.flush()
            os.fsync(out.fileno())
            out.close()
            checked_original(proposal)
            os.replace(temp, target)
        finally:
            temp.unlink(missing_ok=True)
    return Path(backup.name)


class SingleWrite:
    """Require a matching callback and consume its grant once, even if the handler fails."""

    def __init__(self, name: str, args: dict, write: Callable[[], None]):
        self.name = name
        self.args = args.copy()
        self.write = write
        self._lock = threading.Lock()
        self.requested = self.granted = self.executed = self.invalid = False

    def authorize(self, decision: Callable) -> Callable:
        def approve(name: str, args: dict, approval_id: str) -> bool:
            with self._lock:
                if self.requested or self.invalid or (name, args) != (self.name, self.args):
                    self.invalid = True
                    return False
                self.requested = True
                self.granted = bool(decision(name, args.copy(), approval_id))
                return self.granted

        return approve

    def execute(self, args: dict) -> str:
        with self._lock:
            if not self.granted or self.invalid or args != self.args:
                self.invalid = True
                raise PermissionError("No matching single-use approval")
            self.granted = False
            self.write()
            self.executed = True
            return json.dumps({"applied": True})


def patch_tool(gate: SingleWrite) -> Callable:
    @tool(min_scope="WRITE_SAFE", idempotent=False)
    def apply_config_patch(proposal_id: str) -> str:
        """Apply the specified local proposal exactly once with a mandatory backup."""
        return gate.execute({"proposal_id": proposal_id})

    return apply_config_patch


SCRATCH_CONTENT = b"import openminion\nprint(openminion.__version__)\n"


def scratch_write(directory: Path, filename: str) -> tuple[SingleWrite, Callable]:
    root = directory.resolve()
    target = root / filename
    if target.parent != root or target.name != filename or target.exists() or target.is_symlink():
        raise ValueError("Expected a fresh scratch filename")

    def write() -> None:
        if target.resolve() != target:
            raise PermissionError("Scratch path changed")
        with target.open("xb") as out:
            out.write(SCRATCH_CONTENT)

    gate = SingleWrite("write_repro_script", {"filename": filename}, write)

    @tool(min_scope="WRITE_SAFE", idempotent=False)
    def write_repro_script(filename: str) -> str:
        """Write the fixed SDK version probe to the specified scratch filename."""
        return gate.execute({"filename": filename})

    return gate, write_repro_script
