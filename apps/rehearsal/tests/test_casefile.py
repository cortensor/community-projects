import pytest
from pydantic import ValidationError

from rehearsal.casefile import Plan


def test_rejects_duplicate_ids() -> None:
    with pytest.raises(ValidationError):
        Plan(skill="x", cases=[{"id": "a", "request": "r", "expect": "use"}, {"id": "a", "request": "r", "expect": "skip"}])


def test_rejects_bad_expect_and_ids() -> None:
    with pytest.raises(ValidationError):
        Plan(skill="x", cases=[{"id": "a", "request": "r", "expect": "maybe"}])
    with pytest.raises(ValidationError):
        Plan(skill="x", cases=[{"id": "has space", "request": "r", "expect": "use"}])
