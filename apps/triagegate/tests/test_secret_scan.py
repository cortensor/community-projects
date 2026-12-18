import pytest

from triagegate.models import Issue, ModelTriage, SecretHit
from triagegate.secret_scan import load_patterns, merge, merge_failed, redact_issue, scan


@pytest.fixture
def patterns():
    return load_patterns("policies/secret_patterns.json")


def make_issue(title="", body=""):
    return Issue(id="I-1", title=title, body=body, author="reporter", created_at="2026-12-03")


@pytest.mark.parametrize(
    "pattern_id, match, miss",
    [
        ("aws_access_key_id", "AKIA" + "A" * 16, "AKIA" + "A" * 15),
        ("github_pat", "ghp_" + "A" * 36, "ghp_" + "A" * 35),
        ("github_fine_grained_pat", "github_pat_" + "A_" * 41, "github_pat_" + "A_" * 40),
        ("private_key_header", "-----BEGIN RSA " + "PRIVATE KEY-----", "-----BEGIN PUBLIC KEY-----"),
    ],
)
def test_patterns_and_redaction(patterns, pattern_id, match, miss):
    issue = make_issue(title=f"{match} {match}", body=f"prefix {match} suffix")
    assert scan(issue, patterns) == [
        SecretHit(pattern_id=pattern_id, field="title"),
        SecretHit(pattern_id=pattern_id, field="body"),
    ]
    assert scan(make_issue(title=miss, body=miss), patterns) == []

    redacted = redact_issue(issue, patterns)
    marker = f"[REDACTED:{pattern_id}]"
    assert redacted.title == f"{marker} {marker}"
    assert redacted.body == f"prefix {marker} suffix"
    assert match not in f"{redacted.id}: {redacted.title}\n\n{redacted.body}"
    assert issue.body == f"prefix {match} suffix"


def test_scan_order_and_overlapping_redaction(patterns):
    aws = "AKIA" + "A" * 16
    header = f"-----BEGIN {aws} PRIVATE KEY-----"
    issue = make_issue(title=header, body=aws)
    assert [(hit.pattern_id, hit.field) for hit in scan(issue, patterns)] == [
        ("aws_access_key_id", "title"), ("private_key_header", "title"),
        ("aws_access_key_id", "body"),
    ]
    assert redact_issue(issue, patterns).title == "[REDACTED:private_key_header]"


def test_merge(patterns):
    hits = scan(make_issue(body="AKIA" + "A" * 16), patterns)
    model = ModelTriage(
        issue_id="I-1", category="docs", labels=["docs"], duplicate_of="I-2", rationale="summary",
    )
    merged = merge(model, hits)
    assert (merged.category, merged.model_category, merged.private_security) == ("security", "docs", True)
    assert merged.secret_pattern_hits == hits
    assert (merged.labels, merged.duplicate_of, merged.rationale) == (["docs"], "I-2", "summary")
    assert merged.applied_labels == []

    for category, private in [("security", False), ("docs", True), ("docs", False)]:
        classified = merge(model.model_copy(update={"category": category, "private_security": private}), [])
        assert (classified.category, classified.private_security) == (category, private)
        assert classified.secret_pattern_hits == []

    for failed_hits in (hits, []):
        failed = merge_failed("I-1", failed_hits)
        assert (failed.category, failed.labels, failed.private_security) == (
            None, ["needs-triage"], bool(failed_hits),
        )
        assert failed.secret_pattern_hits == failed_hits
