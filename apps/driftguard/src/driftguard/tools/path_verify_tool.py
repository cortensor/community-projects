"""Read-only OpenMinion @tool verifying referenced relative repository paths."""

from __future__ import annotations

from pathlib import Path

from openminion import tool

from driftguard.domain.models import EvidenceRecord, VerdictStatus
from driftguard.tools.path_sandbox import SandboxViolationError, resolve_repo_path


@tool(min_scope="READ_ONLY", idempotent=True)
def verify_repo_path(repo_path: str, referenced_path: str, claim_id: str) -> str:
    """Confirm whether referenced_path exists inside the canonicalized repo_path."""
    root = Path(repo_path).resolve()
    try:
        resolved = resolve_repo_path(root, referenced_path)
    except SandboxViolationError as exc:
        return EvidenceRecord(
            claim_id=claim_id,
            status=VerdictStatus.INCONCLUSIVE,
            expected=referenced_path,
            actual=str(exc),
            verifier_tool="verify_repo_path",
        ).model_dump_json(indent=2)

    exists = resolved.exists()
    return EvidenceRecord(
        claim_id=claim_id,
        status=VerdictStatus.VERIFIED if exists else VerdictStatus.DRIFT,
        expected=referenced_path,
        actual=f"Path exists at {resolved.relative_to(root).as_posix()}" if exists else f"Missing path: {referenced_path}",
        verifier_tool="verify_repo_path",
    ).model_dump_json(indent=2)
