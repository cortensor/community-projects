from __future__ import annotations

from openminion_triage.observations import (
    MATCH_NAMED,
    MATCH_NONE,
    MATCH_PARTIAL,
    MATCH_VALUES,
    MATCH_VERBATIM,
    ObservationLog,
    claim_numbers,
    fact_match_kind,
)


def test_a_log_records_the_arguments_and_the_facts() -> None:
    log = ObservationLog()
    log.record("read_issue", {"issue_id": "ISS-101"}, {"id": "ISS-101"}, "{}")
    log.record("list_issues", {"limit": 20}, {"count": 5}, "[]")
    assert log.tool_names == ["read_issue", "list_issues"]
    assert log.observations[0].sequence == 1
    assert log.observations[1].sequence == 2
    assert log.observations[0].arguments == {"issue_id": "ISS-101"}


def test_a_verbatim_claim_is_matched_to_its_tool() -> None:
    log = ObservationLog()
    log.record(
        "read_issue",
        {"issue_id": "ISS-101"},
        {"body": "The process aborts with an unhandled FileNotFoundError"},
        "{}",
    )
    link = log.link_claim("The process aborts with an unhandled FileNotFoundError")
    assert link.tool == "read_issue"
    assert link.match == MATCH_VERBATIM


def test_a_partial_claim_is_matched_to_its_tool() -> None:
    log = ObservationLog()
    log.record(
        "read_issue",
        {"issue_id": "ISS-101"},
        {"body": "The process aborts with an unhandled FileNotFoundError"},
        "{}",
    )
    link = log.link_claim("An unhandled FileNotFoundError aborts the process")
    assert link.tool == "read_issue"
    assert link.match == MATCH_PARTIAL


def test_a_claim_that_names_the_tool_is_linked() -> None:
    log = ObservationLog()
    log.record("issue_stats", {}, {"issues": 5}, "{}")
    link = log.link_claim("issue_stats says the corpus is small")
    assert link.tool == "issue_stats"
    assert link.match == MATCH_NAMED
    restated = log.link_claim("issue_stats says the corpus has five issues")
    assert restated.match == MATCH_VALUES


def test_an_unsupported_claim_is_not_linked() -> None:
    log = ObservationLog()
    log.record("read_issue", {"issue_id": "ISS-101"}, {"body": "crash on startup"}, "{}")
    link = log.link_claim("the customer wants a refund for last quarter")
    assert link.tool is None
    assert link.match == MATCH_NONE


def test_the_match_kinds_are_ordered_by_strength() -> None:
    assert fact_match_kind("abc def ghi jkl", "abc def ghi jkl") == MATCH_VERBATIM
    assert fact_match_kind("abc def ghi jkl", "abc def") is None
    assert fact_match_kind("", "abc") is None


def _issue_log() -> ObservationLog:
    log = ObservationLog()
    log.record(
        "read_issue",
        {"issue_id": "ISS-101"},
        {
            "id": "ISS-101",
            "labels": ["bug", "startup", "python"],
            "signals": {"reproduction_rate": 1.0, "user_reports": 12.0},
        },
        "{}",
    )
    return log


def test_a_claim_that_restates_the_labels_is_linked_by_value() -> None:
    link = _issue_log().link_claim("Tracker labels: bug, startup, python.")
    assert link.tool == "read_issue"
    assert link.match == MATCH_VALUES


def test_a_claim_that_states_a_number_and_its_field_is_linked_by_value() -> None:
    link = _issue_log().link_claim("The tracker records a 100% reproduction rate.")
    assert link.tool == "read_issue"
    assert link.match == MATCH_VALUES


def test_a_number_written_as_a_word_is_read_as_a_number() -> None:
    log = ObservationLog()
    log.record("read_issue", {}, {"signals": {"user_reports": 3.0}}, "{}")
    assert log.link_claim("The tracker records three user reports.").match == MATCH_VALUES
    assert claim_numbers("three user reports and 80%") == {3.0, 0.8}


def test_a_number_without_its_field_name_is_not_evidence() -> None:
    link = _issue_log().link_claim("The fix should take 12 hours.")
    assert link.match == MATCH_NONE


def test_a_wrong_number_is_not_evidence() -> None:
    link = _issue_log().link_claim("The tracker records 40 user reports.")
    assert link.match == MATCH_NONE


def test_one_label_alone_is_not_evidence() -> None:
    link = _issue_log().link_claim("This looks like a bug to me.")
    assert link.match == MATCH_NONE
