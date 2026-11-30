import pytest
from pydantic import ValidationError

from changewatch.models import FileClusterReview, ReportIntro


def test_cluster_review_roundtrip() -> None:
    review = FileClusterReview(
        cluster="src",
        summary="Pricing rounds per line now.",
        risk_level="high",
        behavior_changes=["totals are rounded per line"],
        tests_missing=["no pricing test updated"],
        notable_files=["src/pricing.py"],
    )
    again = FileClusterReview.model_validate_json(review.model_dump_json())
    assert again == review


def test_cluster_review_rejects_bad_risk() -> None:
    with pytest.raises(ValidationError):
        FileClusterReview(cluster="src", summary="x", risk_level="extreme")


def test_report_intro_defaults() -> None:
    intro = ReportIntro(headline="h", overall_risk="low")
    assert intro.delta_since_last_run == ""
    assert intro.recommendations == []
