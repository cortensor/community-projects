"""Deterministic ground-truth evidence verification and gated patch export pipeline."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from pydantic import BaseModel

from driftguard.agents.approval_policy import ApprovalAuditLog, ApprovalMode, build_approval_callback
from driftguard.domain.models import (
    Claim,
    ClaimKind,
    DriftFinding,
    EvidenceRecord,
    PatchProposal,
    VerdictStatus,
)
from driftguard.domain.patch_formatter import build_unified_diff
from driftguard.memory.baseline_store import BaselineEntry, BaselineMemoryStore
from driftguard.tools.claim_scan_tool import scan_markdown_claims
from driftguard.tools.cli_verify_tool import verify_cli_command
from driftguard.tools.import_verify_tool import verify_python_symbol
from driftguard.tools.patch_export_tool import write_patch_bundle
from driftguard.tools.path_verify_tool import verify_repo_path


class AuditOptions(BaseModel):
    """Execution parameters for a DriftGuard repository audit."""

    repo_path: str
    docs_rel_path: str = "docs"
    cli_binaries: str = "openminion"
    module_name: str = ""
    session_id: str = "driftguard-default"
    resume: bool = False
    provider: str = "gemini"
    model: str | None = None
    approval_mode: ApprovalMode = "pause"
    offline: bool = False
    output_dir: str = ".driftguard/out"


def _extract_subcommand_prefix(tokens: list[str]) -> str:
    parts: list[str] = []
    for tok in tokens[1:4]:
        if tok.startswith(("-", "<", "[", "{", ".", "/")) or "=" in tok or "\\" in tok:
            break
        parts.append(tok)
    return " ".join(parts)


def _verify_single_claim(claim: Claim, options: AuditOptions) -> EvidenceRecord:
    if claim.kind == ClaimKind.CLI_COMMAND:
        module = options.module_name.strip() or (claim.tokens[0] if claim.tokens else "")
        sub_arg = _extract_subcommand_prefix(claim.tokens)
        raw = verify_cli_command(options.repo_path, module, sub_arg, claim.raw_text, claim.claim_id)
        return EvidenceRecord.model_validate_json(raw)

    if claim.kind == ClaimKind.PYTHON_IMPORT:
        mod_ref = claim.tokens[0] if claim.tokens else ""
        sym_ref = claim.tokens[1] if len(claim.tokens) > 1 else mod_ref.split(".")[-1]
        raw = verify_python_symbol(options.repo_path, mod_ref, sym_ref, claim.claim_id)
        return EvidenceRecord.model_validate_json(raw)

    path_ref = claim.tokens[0] if claim.tokens else claim.raw_text
    raw = verify_repo_path(options.repo_path, path_ref, claim.claim_id)
    return EvidenceRecord.model_validate_json(raw)


def _draft_patch_proposal(repo_root: Path, finding: DriftFinding) -> PatchProposal | None:
    target = repo_root / finding.claim.source_file
    if not target.is_file():
        return None
    original = target.read_text(encoding="utf-8", errors="replace")
    lines = original.splitlines(keepends=True)
    idx = finding.claim.line_number - 1
    if idx < 0 or idx >= len(lines):
        return None
    comment = f"<!-- DriftGuard Review ({finding.claim.kind.value}): {finding.evidence.actual} -->\n"
    updated_lines = [*lines[:idx], comment, *lines[idx:]]
    diff = build_unified_diff(finding.claim.source_file, original, "".join(updated_lines))
    if not diff:
        return None
    return PatchProposal(
        target_file=finding.claim.source_file,
        unified_diff=diff,
        rationale=f"Annotate drifted line {finding.claim.line_number}: {finding.evidence.actual}",
    )


def run_deterministic_evidence_pass(
    options: AuditOptions,
    baseline: BaselineMemoryStore,
) -> tuple[int, list[DriftFinding], list[PatchProposal]]:
    """Run READ_ONLY ground-truth tools deterministically and save baseline snapshot."""
    scanned = json.loads(scan_markdown_claims(options.repo_path, options.docs_rel_path, options.cli_binaries))
    claims = [Claim.model_validate(item) for item in scanned.get("claims", [])]
    waived = baseline.waived_claim_ids()

    repo_root = Path(options.repo_path).resolve()
    findings: list[DriftFinding] = []
    patches: list[PatchProposal] = []
    baseline_entries: list[BaselineEntry] = []

    for claim in claims:
        if claim.claim_id in waived:
            baseline_entries.append(
                BaselineEntry(
                    claim_id=claim.claim_id,
                    status=VerdictStatus.WAIVED.value,
                    source_file=claim.source_file,
                    raw_text=claim.raw_text,
                    waived_reason="Preserved from MemoryBundle waiver.",
                )
            )
            continue

        evidence = _verify_single_claim(claim, options)
        baseline_entries.append(
            BaselineEntry(
                claim_id=claim.claim_id,
                status=evidence.status.value,
                source_file=claim.source_file,
                raw_text=claim.raw_text,
            )
        )
        if evidence.status != VerdictStatus.DRIFT:
            continue

        severity = "high" if claim.kind != ClaimKind.REPO_PATH else "medium"
        finding = DriftFinding(
            claim=claim,
            evidence=evidence,
            severity=severity,
            explanation=f"Documentation claim at {claim.source_file}:{claim.line_number} failed verification.",
            suggested_fix=f"Update or remove `{claim.raw_text}` based on: {evidence.actual}",
        )
        findings.append(finding)
        proposal = _draft_patch_proposal(repo_root, finding)
        if proposal is not None:
            patches.append(proposal)

    baseline.save_entries(baseline_entries, repo_root.name)
    return len(claims), findings, patches


def export_gated_patches(
    options: AuditOptions,
    patches: list[PatchProposal],
    confirm_fn: Callable[[str], bool] | None,
) -> list[PatchProposal]:
    """Export unified diff proposals only when permitted by ApprovalMode."""
    audit_log = ApprovalAuditLog()
    callback = build_approval_callback(options.approval_mode, {"write_patch_bundle"}, audit_log)
    exported: list[PatchProposal] = []
    for idx, patch in enumerate(patches):
        if options.approval_mode == "pause":
            allowed = bool(confirm_fn and confirm_fn(f"Export patch proposal for {patch.target_file}?"))
        else:
            allowed = bool(callback and callback("write_patch_bundle", {"target": patch.target_file}, f"offline-{idx}"))
        if not allowed:
            break
        res = json.loads(write_patch_bundle(options.repo_path, patch.target_file, patch.unified_diff, patch.rationale))
        if res.get("written"):
            exported.append(patch)
    return exported
