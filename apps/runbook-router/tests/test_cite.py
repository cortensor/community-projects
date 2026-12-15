"""The deterministic citation validator - the part that makes a claim checkable."""

from __future__ import annotations

from runbook_router.cite import document_resolver, normalize_text, validate_answer
from runbook_router.schemas import QUOTE_MAX_CHARS, Answer, Citation


def _answer(**overrides) -> Answer:
    payload = {
        "status": "answered",
        "steps": ["Check the ratio first."],
        "citations": [],
        "missing": [],
        "confidence": "medium",
    }
    payload.update(overrides)
    return Answer(**payload)


def _citation(document, heading="Triage (first 5 minutes)", quote=None):
    return Citation(
        skill_id=document.skill_id,
        skill_version=document.version,
        heading=heading,
        quote=quote or "Check `payments_webhook_http_5xx_ratio` first, then count failures",
    )


def test_normalize_collapses_whitespace_and_case():
    assert normalize_text("  Hello\n\n World  ") == "hello world"


def test_normalize_drops_inline_markdown_only():
    assert normalize_text("Check `ratio` and **this** *word*") == "check ratio and this word"


def test_quote_without_backticks_still_verifies(document):
    # Measured on a live model run: the words were right, the backticks were dropped.
    quote = (
        "Check payments_webhook_http_5xx_ratio first, then count failures with "
        'grep -c "HTTP 500" /var/log/webhook.log'
    )
    result = validate_answer(
        _answer(citations=[_citation(document, quote=quote)]),
        document_resolver({(document.skill_id, document.version): document}),
    )
    assert result.answer.status == "answered"
    assert result.valid_citations == 1


def test_an_added_word_is_still_a_paraphrase(document):
    quote = (
        "Check `payments_webhook_http_5xx_ratio` first, then count failures with "
        '`grep -c "HTTP 500"` probably'
    )
    result = validate_answer(
        _answer(citations=[_citation(document, quote=quote)]),
        document_resolver({(document.skill_id, document.version): document}),
    )
    assert result.answer.status == "insufficient_runbook"


def test_valid_citation_survives(document):
    result = validate_answer(_answer(citations=[_citation(document)]), document_resolver({(document.skill_id, document.version): document}))
    assert result.answer.status == "answered"
    assert result.valid_citations == 1
    assert result.downgraded is False


def test_whitespace_and_case_differences_still_match(document):
    quote = "check   `payments_webhook_http_5xx_ratio` FIRST, then COUNT failures"
    result = validate_answer(
        _answer(citations=[_citation(document, quote=quote)]),
        document_resolver({(document.skill_id, document.version): document}),
    )
    assert result.answer.status == "answered"


def test_quote_must_be_verbatim(document):
    citation = _citation(document, quote="Check the latency ratio first")
    result = validate_answer(
        _answer(citations=[citation]),
        document_resolver({(document.skill_id, document.version): document}),
    )
    assert result.answer.status == "insufficient_runbook"
    assert result.downgraded is True
    assert any(reason.startswith("quote_not_in_runbook") for reason in result.reasons)


def test_unknown_heading_is_rejected(document):
    citation = _citation(document, heading="Incident commander")
    result = validate_answer(
        _answer(citations=[citation]),
        document_resolver({(document.skill_id, document.version): document}),
    )
    assert any(reason.startswith("unknown_heading") for reason in result.reasons)
    assert result.answer.citations == []


def test_quote_from_another_section_is_rejected(document):
    citation = _citation(document, heading="Replay", quote="Check `payments_webhook_http_5xx_ratio` first")
    result = validate_answer(
        _answer(citations=[citation]),
        document_resolver({(document.skill_id, document.version): document}),
    )
    assert any(reason.startswith("quote_not_under_heading") for reason in result.reasons)


def test_unknown_version_is_rejected(document):
    citation = Citation(
        skill_id=document.skill_id,
        skill_version="deadbeef",
        heading="Triage (first 5 minutes)",
        quote="Check `payments_webhook_http_5xx_ratio` first",
    )
    result = validate_answer(_answer(citations=[citation]), document_resolver({}))
    assert any(reason.startswith("unknown_version") for reason in result.reasons)
    assert result.answer.status == "insufficient_runbook"


def test_answered_without_citation_is_downgraded(document):
    result = validate_answer(_answer(), document_resolver({}))
    assert result.answer.status == "insufficient_runbook"
    assert result.downgraded is True
    assert "no_citations" in result.reasons


def test_high_confidence_without_citation_is_never_allowed(document):
    result = validate_answer(_answer(confidence="high"), document_resolver({}))
    assert result.answer.confidence == "low"
    assert result.answer.status == "insufficient_runbook"


def test_answered_without_steps_is_downgraded(document):
    result = validate_answer(
        _answer(steps=[], citations=[_citation(document)]),
        document_resolver({(document.skill_id, document.version): document}),
    )
    assert result.answer.status == "insufficient_runbook"
    assert "no_steps" in result.reasons


def test_long_quote_is_trimmed_and_recorded(document):
    long_quote = "Check `payments_webhook_http_5xx_ratio` first, then count failures with `grep -c \"HTTP 500\" /var/log/webhook.log`." + " extra" * 60
    result = validate_answer(
        _answer(citations=[_citation(document, quote=long_quote)]),
        document_resolver({(document.skill_id, document.version): document}),
    )
    assert result.valid_citations == 1
    assert len(result.answer.citations[0].quote) <= QUOTE_MAX_CHARS
    assert any(reason.startswith("quote_trimmed") for reason in result.reasons)


def test_refusal_keeps_no_citations(document):
    answer = _answer(status="insufficient_runbook", citations=[_citation(document)], missing=["a refund runbook"])
    result = validate_answer(answer, document_resolver({(document.skill_id, document.version): document}))
    assert result.answer.status == "insufficient_runbook"
    assert result.answer.citations == []
    assert result.answer.missing == ["a refund runbook"]


def test_refusal_gains_a_missing_reason_when_empty():
    result = validate_answer(_answer(status="insufficient_runbook", steps=[], citations=[], missing=[]), document_resolver({}))
    assert result.answer.missing


def test_steps_are_capped(document):
    answer = _answer(steps=[f"step {index}" for index in range(12)], citations=[_citation(document)])
    result = validate_answer(answer, document_resolver({(document.skill_id, document.version): document}))
    assert len(result.answer.steps) == 8
    assert "steps_truncated" in result.reasons


def test_one_bad_citation_does_not_discard_a_good_one(document):
    good = _citation(document)
    bad = _citation(document, quote="not in the file at all")
    result = validate_answer(
        _answer(citations=[good, bad]),
        document_resolver({(document.skill_id, document.version): document}),
    )
    assert result.answer.status == "answered"
    assert len(result.answer.citations) == 1
    assert result.reasons


def test_resolver_alias_star_matches_active_version(document):
    result = validate_answer(
        _answer(citations=[_citation(document)]),
        document_resolver({(document.skill_id, "*"): document}),
    )
    assert result.answer.status == "answered"


def test_summary_is_human_readable(document):
    result = validate_answer(_answer(), document_resolver({}))
    assert "0/0" in result.summary() or "citations verified" in result.summary()
