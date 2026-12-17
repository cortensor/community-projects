"""OpenMinion @tool definitions with READ_ONLY and WRITE_SAFE permission scopes."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Callable

from openminion import tool

from .models import SecurityFinding
from .scanners import (
    compute_deterministic_risk,
    generate_remediation_patch,
    scan_code_and_iac,
    scan_migrations,
    scan_secrets,
)

TraceHook = Callable[[str, str, str | None, str, float | None, dict[str, Any]], None]


def build_scoped_tools(
    payload_ref: dict[str, str],
    findings_sink: list[SecurityFinding],
    artifact_dir: Path,
    emit: TraceHook,
) -> tuple[list[Any], Any]:
    """Create bound OpenMinion @tool callables with explicit scope boundaries.

    Returns (read_only_tools, write_safe_patch_tool).
    """

    @tool(min_scope="READ_ONLY", idempotent=True)
    def scan_release_secrets(target_label: str = "release_bundle") -> str:
        """Scan the submitted release payload for hardcoded secrets, tokens, and keys."""

        t0 = time.perf_counter()
        emit(
            "tool_call",
            "tool:scan_release_secrets",
            "READ_ONLY",
            f"Scanning {target_label} for hardcoded credentials & private keys",
            None,
            {"target_label": target_label},
        )
        found = scan_secrets(payload_ref["text"])
        findings_sink.extend(found)
        ms = round((time.perf_counter() - t0) * 1000, 2)
        summary = {
            "tool": "scan_release_secrets",
            "scope": "READ_ONLY",
            "count": len(found),
            "findings": [f.model_dump() for f in found],
        }
        emit(
            "tool_result",
            "tool:scan_release_secrets",
            "READ_ONLY",
            f"Found {len(found)} secret leak(s)",
            ms,
            {"count": len(found)},
        )
        return json.dumps(summary)

    @tool(min_scope="READ_ONLY", idempotent=True)
    def scan_code_and_infra(target_label: str = "release_bundle") -> str:
        """Scan source code, Dockerfiles, and Kubernetes manifests for injection & privilege flaws."""

        t0 = time.perf_counter()
        emit(
            "tool_call",
            "tool:scan_code_and_infra",
            "READ_ONLY",
            f"Auditing {target_label} for SQLi, shell=True, and privileged IaC",
            None,
            {"target_label": target_label},
        )
        found = scan_code_and_iac(payload_ref["text"])
        findings_sink.extend(found)
        ms = round((time.perf_counter() - t0) * 1000, 2)
        summary = {
            "tool": "scan_code_and_infra",
            "scope": "READ_ONLY",
            "count": len(found),
            "findings": [f.model_dump() for f in found],
        }
        emit(
            "tool_result",
            "tool:scan_code_and_infra",
            "READ_ONLY",
            f"Found {len(found)} code/IaC violation(s)",
            ms,
            {"count": len(found)},
        )
        return json.dumps(summary)

    @tool(min_scope="READ_ONLY", idempotent=True)
    def scan_db_migrations(target_label: str = "release_bundle") -> str:
        """Detect destructive or locking SQL migrations requiring human sign-off."""

        t0 = time.perf_counter()
        emit(
            "tool_call",
            "tool:scan_db_migrations",
            "READ_ONLY",
            f"Inspecting {target_label} for destructive SQL DDL/DML",
            None,
            {"target_label": target_label},
        )
        found = scan_migrations(payload_ref["text"])
        findings_sink.extend(found)
        ms = round((time.perf_counter() - t0) * 1000, 2)
        summary = {
            "tool": "scan_db_migrations",
            "scope": "READ_ONLY",
            "count": len(found),
            "findings": [f.model_dump() for f in found],
        }
        emit(
            "tool_result",
            "tool:scan_db_migrations",
            "READ_ONLY",
            f"Found {len(found)} migration hazard(s)",
            ms,
            {"count": len(found)},
        )
        return json.dumps(summary)

    @tool(min_scope="READ_ONLY", idempotent=True)
    def compute_policy_score() -> str:
        """Compute deterministic composite risk score (0-100) and policy baseline."""

        t0 = time.perf_counter()
        score, baseline = compute_deterministic_risk(findings_sink)
        ms = round((time.perf_counter() - t0) * 1000, 2)
        emit(
            "tool_result",
            "tool:compute_policy_score",
            "READ_ONLY",
            f"Deterministic risk={score}/100, baseline={baseline}",
            ms,
            {"risk_score": score, "baseline": baseline},
        )
        return json.dumps({"risk_score": score, "baseline_decision": baseline})

    @tool(min_scope="WRITE_SAFE", idempotent=False)
    def stage_remediation_patch(run_id: str) -> str:
        """Write a reviewable remediation patch artifact to the local sandboxed artifact directory."""

        t0 = time.perf_counter()
        emit(
            "tool_call",
            "tool:stage_remediation_patch",
            "WRITE_SAFE",
            f"Staging remediation patch artifact for run {run_id}",
            None,
            {"run_id": run_id},
        )
        artifact_dir.mkdir(parents=True, exist_ok=True)
        patch_text = generate_remediation_patch(findings_sink)
        out_path = artifact_dir / f"{run_id}_remediation.md"
        out_path.write_text(patch_text, encoding="utf-8")
        ms = round((time.perf_counter() - t0) * 1000, 2)
        emit(
            "tool_result",
            "tool:stage_remediation_patch",
            "WRITE_SAFE",
            f"Staged patch artifact at {out_path.name}",
            ms,
            {"path": str(out_path), "bytes": len(patch_text)},
        )
        return json.dumps({"artifact_path": str(out_path), "patch_preview": patch_text[:600]})

    read_only_tools = [
        scan_release_secrets,
        scan_code_and_infra,
        scan_db_migrations,
        compute_policy_score,
    ]
    return read_only_tools, stage_remediation_patch
