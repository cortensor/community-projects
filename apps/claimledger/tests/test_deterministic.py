"""Unit tests for deterministic claim splitting and evidence normalization."""

from claim_ledger.deterministic import normalize_source, split_atomic_claims, split_sentences


def test_split_sentences_protects_abbreviations():
    text = "Dr. Ada reviewed the trial. It enrolled 180 participants! Results were mixed?"
    assert split_sentences(text) == [
        "Dr. Ada reviewed the trial.",
        "It enrolled 180 participants!",
        "Results were mixed?",
    ]


def test_split_atomic_claims_assigns_stable_ids_and_splits_but():
    claims = split_atomic_claims("The first result improved. The second result failed but clinicians reviewed it.")
    assert [claim.claim_id for claim in claims] == ["C001", "C002", "C003"]
    assert claims[1].text == "The second result failed"
    assert claims[2].text == "clinicians reviewed it."


def test_empty_claim_is_rejected():
    import pytest

    with pytest.raises(ValueError, match="at least one"):
        split_atomic_claims("  ")


def test_evidence_ids_are_stable_and_source_scoped():
    first = normalize_source("SRC1", "one.txt", "First fact. Second fact.")
    again = normalize_source("SRC1", "one.txt", "First fact. Second fact.")
    second = normalize_source("SRC2", "two.txt", "First fact. Second fact.")
    assert first == again
    assert [row.evidence_id for row in first.sentences] == ["SRC1:S001", "SRC1:S002"]
    assert [row.evidence_id for row in second.sentences] == ["SRC2:S001", "SRC2:S002"]
    assert first.sentences[0].content_sha256 == first.content_sha256
    assert first.sentences[0].source_id == "SRC1"
