"""OpenMinion tool declarations around the deterministic evidence engine."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openminion import tool
from pydantic import ValidationError

from .deterministic import compare_claim_evidence, load_sources, round_confidence
from .models import (
    AuditArtifact,
    ClaimVerdict,
    EvidenceMode,
    EvidenceSentence,
    VerdictStatus,
    validate_audit,
)
from .persistence import atomic_write_json

SUPPORT_THRESHOLD = 0.55


def _validate_rows(evidence: list[dict[str, object]]) -> list[EvidenceSentence]:
    try:
        return [EvidenceSentence.model_validate(row) for row in evidence]
    except ValidationError as exc:
        raise ValueError(f"invalid evidence record: {exc}") from exc


@tool(min_scope="READ_ONLY", idempotent=True)
def read_local_sources(paths: list[str]) -> list[dict[str, object]]:
    """Read and normalize operator-cited local UTF-8 source snapshots."""

    return [source.model_dump(mode="json") for source in load_sources(paths)]


@tool(min_scope="READ_ONLY", idempotent=True)
def split_claim_text(claim_text: str) -> list[dict[str, object]]:
    """Split claim text into deterministic, checkable atomic sentence records."""

    from .deterministic import split_atomic_claims

    return [row.model_dump(mode="json") for row in split_atomic_claims(claim_text)]


@tool(min_scope="READ_ONLY", idempotent=True)
def score_claim_evidence(claim: str, evidence: list[dict[str, object]]) -> dict[str, object]:
    """Score lexical support and explicit contradiction signals, not truth."""

    rows = _validate_rows(evidence)
    if not rows:
        raise ValueError("at least one evidence record is required")
    ranked = []
    for row in rows:
        signals = compare_claim_evidence(claim, row.text)
        ranked.append({"evidence_id": row.evidence_id, **signals})
    ranked.sort(
        key=lambda row: (
            -bool(row["contradiction"]),
            -float(row["lexical_overlap"]),
            str(row["evidence_id"]),
        )
    )
    return {"support_threshold": SUPPORT_THRESHOLD, "ranked_evidence": ranked}


@tool(min_scope="READ_ONLY", idempotent=True)
def build_verdict(
    claim_id: str,
    claim: str,
    evidence_mode: str,
    evidence: list[dict[str, object]],
    checked_at: str | None = None,
) -> dict[str, object]:
    """Build a verdict entirely from local evidence, including explicit uncertainty."""

    rows = _validate_rows(evidence)
    mode = EvidenceMode(evidence_mode)
    timestamp = checked_at or datetime.now(timezone.utc).isoformat()
    if not rows:
        return ClaimVerdict(
            claim_id=claim_id,
            claim=claim,
            status=VerdictStatus.UNCERTAIN,
            confidence=0.0,
            evidence_ids=[],
            rationale="No cited evidence sentences were available; support is uncertain.",
            checked_at=timestamp,
            evidence_mode=mode,
        ).model_dump(mode="json")
    scored = score_claim_evidence(claim, [row.model_dump(mode="json") for row in rows])
    ranked = scored["ranked_evidence"]
    strongest = ranked[0]
    contradictions = [row for row in ranked if row["contradiction"]]
    support = [
        row for row in ranked
        if not row["contradiction"] and float(row["lexical_overlap"]) >= SUPPORT_THRESHOLD
    ]
    if contradictions:
        chosen = contradictions[0]
        reasons = [
            name for name in ("numeric_mismatch", "negation_mismatch", "antonym_mismatch")
            if chosen[name]
        ]
        status = VerdictStatus.CONTRADICTED
        confidence = max(0.7, float(chosen["lexical_overlap"]))
        rationale = (
            f"Direct deterministic contradiction signal(s): {', '.join(reasons)}. "
            f"Evidence: {chosen['evidence_id']}. This is a local text comparison, not a fact-check."
        )
    elif support:
        chosen = support[0]
        status = VerdictStatus.SUPPORTED
        confidence = float(chosen["lexical_overlap"])
        rationale = (
            f"Lexical Jaccard overlap {confidence:.4f} meets the {SUPPORT_THRESHOLD:.2f} "
            f"threshold against {chosen['evidence_id']}; no numeric, negation, or antonym "
            "mismatch was detected. This does not establish semantic entailment or truth."
        )
    else:
        status = VerdictStatus.UNCERTAIN
        confidence = 0.0
        chosen = strongest
        rationale = (
            f"No evidence reached the lexical support threshold {SUPPORT_THRESHOLD:.2f}; "
            f"best overlap was {chosen['lexical_overlap']:.4f} for {chosen['evidence_id']}. "
            "Support remains uncertain."
        )
    return ClaimVerdict(
        claim_id=claim_id,
        claim=claim,
        status=status,
        confidence=round_confidence(confidence),
        evidence_ids=[str(chosen["evidence_id"])],
        rationale=rationale,
        checked_at=timestamp,
        evidence_mode=mode,
    ).model_dump(mode="json")


@tool(min_scope="READ_ONLY", idempotent=True)
def validate_verdict(
    verdict: dict[str, object], evidence: list[dict[str, object]]
) -> dict[str, object]:
    """Independently reject nonexistent references and invalid scores/statuses."""

    rows = _validate_rows(evidence)
    known_ids = {row.evidence_id for row in rows}
    try:
        checked = ClaimVerdict.model_validate(verdict)
    except ValidationError as exc:
        raise ValueError(f"verdict schema validation failed: {exc}") from exc
    unknown = sorted(set(checked.evidence_ids) - known_ids)
    if unknown:
        raise ValueError(f"verdict references nonexistent evidence IDs: {', '.join(unknown)}")
    if not 0.0 <= checked.confidence <= 1.0:
        raise ValueError("verdict confidence must be within 0..1")
    if checked.status != VerdictStatus.UNCERTAIN and not checked.evidence_ids:
        raise ValueError("supported and contradicted verdicts require evidence references")
    if checked.status == VerdictStatus.UNCERTAIN and checked.confidence != 0.0:
        raise ValueError("uncertain verdicts must report zero confidence")
    return checked.model_dump(mode="json")


@tool
def persist_audit(
    audit: dict[str, object], output_path: str, approved: bool
) -> dict[str, object]:
    """Validate and atomically persist an audit after explicit operator approval."""

    if approved is not True:
        raise PermissionError("audit persistence requires approved=true")
    try:
        artifact = validate_audit(AuditArtifact.model_validate(audit))
    except ValidationError as exc:
        raise ValueError(f"audit schema validation failed: {exc}") from exc
    known_ids = {
        row.evidence_id
        for source in artifact.sources
        for row in source.sentences
    }
    for verdict in artifact.verdicts:
        validate_verdict(
            verdict.model_dump(mode="json"),
            [row.model_dump(mode="json") for rows in artifact.sources for row in rows.sentences],
        )
        if not set(verdict.evidence_ids) <= known_ids:
            raise ValueError("audit contains an unknown evidence reference")
    path = Path(output_path).expanduser().resolve()
    atomic_write_json(path, artifact.model_dump(mode="json"))
    return {"output_path": str(path), "audit_id": artifact.audit_id, "written": True}


def approval_decision(approved: bool) -> Any:
    """Build the SDK callback: only an explicit operator-approved write is granted."""

    def decide(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        del approval_id
        if tool_name != "persist_audit":
            return False
        return approved and args.get("approved") is True

    return decide
