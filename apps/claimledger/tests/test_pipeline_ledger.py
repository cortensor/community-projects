"""End-to-end offline pipeline and durable ledger/follow-up review tests."""

import json

from claim_ledger.models import AtomicClaim, EvidenceMode
from claim_ledger.persistence import append_audit_to_ledger, load_audit, read_ledger
from claim_ledger.pipeline import run_audit


def _extract(sources, local_claims):
    assert sources
    return AtomicClaim(claim_id="C001", text=local_claims[0].text)


def test_pipeline_supported_and_ledger_deduplicates(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("The trial enrolled 180 participants.", encoding="utf-8")
    ledger = tmp_path / "ledger.jsonl"
    audits = []
    for index in range(2):
        result = run_audit(
            "The trial enrolled 180 participants.", [str(source)],
            extraction=_extract, evidence_mode=EvidenceMode.REPLAY, model_run=False,
            output_path=str(tmp_path / f"audit-{index}.json"), approved=True,
            ledger_path=str(ledger),
        )
        audits.append(result.audit)
        assert result.audit.verdicts[0].status.value == "supported"
    assert audits[0].verdicts == audits[1].verdicts
    rows = read_ledger(ledger)
    assert len(rows) == 1
    assert append_audit_to_ledger(audits[0], ledger) == 0


def test_review_links_parent_and_can_change_verdict(tmp_path):
    first_source = tmp_path / "first.txt"
    first_source.write_text("Bananas are yellow.", encoding="utf-8")
    first = run_audit(
        "The trial enrolled 180 participants.", [str(first_source)],
        extraction=_extract, evidence_mode=EvidenceMode.REPLAY, model_run=False,
        output_path=str(tmp_path / "first.json"), approved=True,
    )
    assert first.audit.verdicts[0].status.value == "uncertain"
    extra = tmp_path / "extra.txt"
    extra.write_text("The trial enrolled 180 participants.", encoding="utf-8")
    review = run_audit(
        first.audit.verdicts[0].claim, [str(first_source), str(extra)],
        extraction=_extract, evidence_mode=EvidenceMode.REPLAY, model_run=False,
        output_path=str(tmp_path / "review.json"), approved=True,
        parent_audit_id=first.audit.audit_id, session_id="durable-review-session",
    )
    assert review.audit.parent_audit_id == first.audit.audit_id
    assert review.audit.session_id == "durable-review-session"
    assert review.audit.verdicts[0].status.value == "supported"
    assert load_audit(tmp_path / "review.json").schema_version == 1


def test_artifact_contains_provenance_and_limitations(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("A source sentence.", encoding="utf-8")
    result = run_audit(
        "A source sentence.", [str(source)], extraction=_extract,
        evidence_mode=EvidenceMode.REPLAY, model_run=False,
        output_path=str(tmp_path / "audit.json"), approved=True,
    )
    payload = json.loads((tmp_path / "audit.json").read_text(encoding="utf-8"))
    assert payload["schema_version"] == 1
    assert payload["sources"][0]["content_sha256"]
    assert payload["sources"][0]["sentences"][0]["evidence_id"] == "SRC1:S001"
    assert payload["limitations"]
    assert result.audit.evidence_mode == EvidenceMode.REPLAY
