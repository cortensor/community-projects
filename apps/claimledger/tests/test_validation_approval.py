"""Tests for independent verdict validation and write approval boundaries."""

import pytest

from claim_ledger.models import AuditArtifact, ClaimVerdict
from claim_ledger.tools import approval_decision, persist_audit, validate_verdict


def _row() -> dict[str, object]:
    return {
        "evidence_id": "SRC1:S001",
        "source_id": "SRC1",
        "sentence_index": 0,
        "text": "The trial enrolled 180 participants.",
        "content_sha256": "a" * 64,
    }


def _verdict(**updates: object) -> dict[str, object]:
    verdict = {
        "claim_id": "C001",
        "claim": "The trial enrolled 180 participants.",
        "status": "supported",
        "confidence": 0.8,
        "evidence_ids": ["SRC1:S001"],
        "rationale": "Lexical support only.",
        "checked_at": "2026-01-01T00:00:00+00:00",
        "evidence_mode": "replay",
    }
    verdict.update(updates)
    return verdict


def test_invalid_evidence_references_are_rejected():
    with pytest.raises(ValueError, match="nonexistent evidence"):
        validate_verdict(_verdict(evidence_ids=["SRC1:S999"]), [_row()])


def test_scores_outside_range_are_rejected():
    with pytest.raises(ValueError, match="schema validation"):
        validate_verdict(_verdict(confidence=1.1), [_row()])
    with pytest.raises(ValueError, match="schema validation"):
        validate_verdict(_verdict(confidence=-0.1), [_row()])


def test_approval_callback_denies_unless_explicitly_allowed():
    allowed = approval_decision(True)
    denied = approval_decision(False)
    assert allowed("persist_audit", {"approved": True}, "approval-1") is True
    assert allowed("persist_audit", {"approved": False}, "approval-1") is False
    assert denied("persist_audit", {"approved": True}, "approval-1") is False
    assert allowed("unrelated_tool", {"approved": True}, "approval-1") is False


def test_persist_audit_denies_without_approval(tmp_path):
    output = tmp_path / "audit.json"
    with pytest.raises(PermissionError, match="requires approved"):
        persist_audit({}, str(output), approved=False)
    assert not output.exists()


def test_atomic_write_removes_temporary_file_on_replace_failure(tmp_path, monkeypatch):
    import claim_ledger.persistence as persistence

    output = tmp_path / "audit.json"

    def fail_replace(_source, _destination):
        raise OSError("simulated replace failure")

    monkeypatch.setattr(persistence.os, "replace", fail_replace)
    with pytest.raises(OSError, match="simulated"):
        persistence.atomic_write_json(output, {"ok": True})
    assert list(tmp_path.iterdir()) == []


def test_persist_audit_accepts_a_valid_artifact(tmp_path):
    source = {
        "source_id": "SRC1",
        "path": "source.txt",
        "content_sha256": "a" * 64,
        "sentences": (_row(),),
    }
    audit = AuditArtifact(
        audit_id="audit-test",
        created_at="2026-01-01T00:00:00+00:00",
        original_claim="The trial enrolled 180 participants.",
        evidence_mode="replay",
        model_run=False,
        sources=[source],
        claims=[{"claim_id": "C001", "text": "The trial enrolled 180 participants."}],
        verdicts=[ClaimVerdict.model_validate(_verdict())],
        limitations=["Lexical only."],
    )
    output = tmp_path / "audit.json"
    result = persist_audit(audit.model_dump(mode="json"), str(output), approved=True)
    assert result["written"] is True
    assert output.exists()
