import pytest
from pydantic import ValidationError

from evidence_desk.memory_store import ClaimMemory
from evidence_desk.models import EvidenceVerdict, Quote

CLAIM = "Northwind Rail revenue rose 12% to $4.2 million in the third quarter"


def test_duplicate_memory_across_instances(tmp_path):
    db = tmp_path / "claims.db"
    with ClaimMemory(db) as memory:
        assert not memory.check_duplicate(CLAIM).is_duplicate
        memory.record(CLAIM, "supported", ["northwind-release.md"])
    # A fresh instance (new process/session) still remembers.
    with ClaimMemory(db) as memory:
        check = memory.check_duplicate(
            "In Q3, Northwind Rail revenue rose 12% to $4.2 million"
        )
        assert check.is_duplicate
        assert check.risk == "high"
        assert check.matched_verdict == "supported"


def test_unrelated_claim_is_not_duplicate(tmp_path):
    with ClaimMemory(tmp_path / "claims.db") as memory:
        memory.record(CLAIM, "supported", [])
        check = memory.check_duplicate("The council approved a new bus lane downtown")
        assert not check.is_duplicate
        assert check.risk == "low"


def test_quote_offset_validation():
    with pytest.raises(ValidationError):
        Quote(source_id="x", text="abc", start=10, end=5)


def test_verdict_validation_rejects_bad_confidence():
    with pytest.raises(ValidationError):
        EvidenceVerdict(verdict="supported", confidence=1.5)


def test_verdict_json_roundtrip():
    verdict = EvidenceVerdict(
        verdict="supported",
        confidence=0.9,
        supporting_quotes=[Quote(source_id="s", text="abc", start=0, end=3)],
        reasoning="ok",
    )
    restored = EvidenceVerdict.model_validate_json(verdict.model_dump_json())
    assert restored == verdict
