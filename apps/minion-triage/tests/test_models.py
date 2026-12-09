import pytest
from pydantic import ValidationError

from minion_triage.models import IssueTriage, TriageReport


def test_report_roundtrip():
    report = TriageReport(
        repo="a/b",
        issue_count=1,
        highlights="h",
        items=[
            IssueTriage(
                number=1,
                title="t",
                category="bug",
                priority="P1",
                summary="s",
                rationale="r",
            )
        ],
    )
    again = TriageReport.model_validate_json(report.model_dump_json())
    assert again == report
    assert again.items[0].suggested_labels == []
    assert again.items[0].needs_info is False


def test_invalid_category_rejected():
    with pytest.raises(ValidationError):
        IssueTriage(
            number=1,
            title="t",
            category="urgent",  # not in the Literal
            priority="P1",
            summary="s",
            rationale="r",
        )
