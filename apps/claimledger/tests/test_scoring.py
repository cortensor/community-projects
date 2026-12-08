"""Tests for lexical scoring, contradiction signals, and uncertainty."""

import pytest

from claim_ledger.deterministic import compare_claim_evidence, support_score
from claim_ledger.tools import build_verdict


def _row(text: str, evidence_id: str = "SRC1:S001") -> dict[str, object]:
    return {
        "evidence_id": evidence_id,
        "source_id": "SRC1",
        "sentence_index": 0,
        "text": text,
        "content_sha256": "a" * 64,
    }


def test_support_score_is_jaccard_overlap():
    score = support_score("the cat sat", "cat sat")
    assert 0.0 <= score <= 1.0
    assert score == pytest.approx(1.0)


def test_numeric_mismatch_contradicts_even_with_high_overlap():
    claim = "The trial enrolled 240 participants."
    evidence = "The trial enrolled 180 participants."
    signals = compare_claim_evidence(claim, evidence)
    assert signals["numeric_mismatch"] is True
    assert signals["contradiction"] is True
    verdict = build_verdict("C001", claim, "replay", [_row(evidence)])
    assert verdict["status"] == "contradicted"
    assert verdict["evidence_ids"] == ["SRC1:S001"]


def test_negation_and_antonym_mismatches_are_detected():
    assert compare_claim_evidence("The drug is safe.", "The drug is unsafe.")["antonym_mismatch"]
    assert compare_claim_evidence("The trial succeeded.", "The trial did not succeed.")["negation_mismatch"]


def test_irrelevant_negation_does_not_create_a_contradiction():
    signals = compare_claim_evidence(
        "The therapy works for every diagnosed patient.",
        "No evidence was collected for other patient populations.",
    )
    assert signals["negation_mismatch"] is True
    assert signals["contradiction"] is False


def test_no_evidence_returns_explicit_uncertainty():
    verdict = build_verdict("C001", "A claim with no source.", "replay", [])
    assert verdict["status"] == "uncertain"
    assert verdict["confidence"] == 0.0
    assert verdict["evidence_ids"] == []
    assert verdict["evidence_mode"] == "replay"


def test_low_overlap_is_uncertain_not_supported():
    verdict = build_verdict(
        "C001", "The launch is scheduled for Tuesday.", "replay", [_row("Bananas are yellow.")]
    )
    assert verdict["status"] == "uncertain"
    assert verdict["confidence"] == 0.0
