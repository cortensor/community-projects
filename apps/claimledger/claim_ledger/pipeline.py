"""Composable audit pipeline shared by live, replay, demo, and review modes."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable
from uuid import uuid4

from .deterministic import load_sources, split_atomic_claims
from .models import (
    AtomicClaim,
    AuditArtifact,
    ClaimVerdict,
    EvidenceMode,
    validate_audit,
)
from .replay_time import replay_checked_at
from .tools import build_verdict, validate_verdict

LIMITATIONS = [
    "Lexical overlap is not semantic entailment and does not prove factual truth.",
    "Evidence is limited to operator-supplied local text snapshots; no web research is performed.",
    "Numeric, negation, and antonym checks are narrow and can miss contextual contradictions.",
    "A supported verdict means cited text supports the claim by this lexical heuristic only.",
    "Replay mode reuses captured model extraction and never represents a live model run.",
]


@dataclass(frozen=True)
class AuditPaths:
    output: str
    ledger: str | None = None


@dataclass(frozen=True)
class AuditResult:
    audit: AuditArtifact
    output_path: str | None
    ledger_appended: int = 0


def _checked_at() -> str:
    return datetime.now(timezone.utc).isoformat()


def _rows(sources: list[dict[str, object]]) -> list[dict[str, object]]:
    return [row for source in sources for row in source["sentences"]]


def run_audit(
    claim_text: str,
    source_paths: list[str],
    *,
    extraction: Callable[[list[dict[str, object]], list[AtomicClaim]], AtomicClaim],
    evidence_mode: EvidenceMode,
    model_run: bool,
    output_path: str | None,
    approved: bool,
    ledger_path: str | None = None,
    session_id: str | None = None,
    parent_audit_id: str | None = None,
    persist: Callable[[AuditArtifact, str, str | None], dict[str, object]] | None = None,
) -> AuditResult:
    """Execute deterministic normalization/scoring/validation, then optional write."""

    if not claim_text.strip():
        raise ValueError("claim text must not be empty")
    if evidence_mode == EvidenceMode.REPLAY and model_run:
        raise ValueError("replay mode must not claim a live model run")
    sources = [source.model_dump(mode="json") for source in load_sources(source_paths)]
    deterministic_claims = split_atomic_claims(claim_text)
    claim = extraction(sources, deterministic_claims)
    if claim.claim_id != "C001" or not claim.text.strip():
        raise ValueError("extraction must return exactly one non-empty C001 claim")
    evidence = _rows(sources)
    if evidence_mode == EvidenceMode.REPLAY:
        timestamp = replay_checked_at(evidence)
        if timestamp is None:
            raise ValueError("replay verdicts require at least one evidence sentence")
    else:
        timestamp = _checked_at()
    raw_verdict = build_verdict(
        claim.claim_id, claim.text, evidence_mode.value, evidence, checked_at=timestamp
    )
    verdict = ClaimVerdict.model_validate(
        validate_verdict(raw_verdict, evidence)
    )
    audit = validate_audit(
        AuditArtifact(
            audit_id=f"audit-{uuid4().hex}",
            created_at=timestamp,
            session_id=session_id,
            parent_audit_id=parent_audit_id,
            original_claim=claim_text,
            evidence_mode=evidence_mode,
            model_run=model_run,
            sources=sources,
            claims=[claim],
            verdicts=[verdict],
            limitations=list(LIMITATIONS),
        )
    )
    if not approved:
        return AuditResult(audit=audit, output_path=None)
    if not output_path:
        raise ValueError("approved audits require an output path")
    if evidence_mode == EvidenceMode.LIVE and persist is None:
        raise ValueError("live audits require an Agent-backed persistence function")
    if evidence_mode == EvidenceMode.REPLAY and persist is not None:
        raise ValueError("replay audits must not use Agent-backed persistence")
    if persist is None:
        from .tools import persist_audit

        write_result = persist_audit(
            audit.model_dump(mode="json"), output_path, approved=True
        )
    else:
        write_result = persist(audit, output_path, session_id)
    appended = 0
    if ledger_path:
        from .persistence import append_audit_to_ledger

        appended = append_audit_to_ledger(audit, ledger_path)
    return AuditResult(
        audit=audit,
        output_path=str(write_result["output_path"]),
        ledger_appended=appended,
    )
