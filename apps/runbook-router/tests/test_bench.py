"""Bench scoring rules R1-R8, on synthetic outcomes rather than a full run."""

from __future__ import annotations

from pathlib import Path

from runbook_router.ask import AskResult, AskTrace
from runbook_router.bench import EvalItem, EvalDataset, resolve_conditions, score_item, summarize
from runbook_router.cite import ValidationResult
from runbook_router.schemas import Answer, Citation


def _result(citations, status="answered", steps=None, missing=None, reasons=None, refused_by=""):
    answer = Answer(
        status=status,
        steps=steps if steps is not None else ["do the thing"],
        citations=citations,
        missing=missing or [],
        confidence="medium",
    )
    validation = ValidationResult(answer=answer, reasons=list(reasons or []), valid_citations=len(citations))
    trace = AskTrace(question="q", backend="test", validator_reasons=list(reasons or []), refused_by=refused_by)
    return AskResult(answer=answer, validation=validation, trace=trace)


def _citation(skill="rb-01-payment-webhook-500", heading="Triage (first 5 minutes)", quote="ratio check"):
    return Citation(skill_id=skill, skill_version="v1", heading=heading, quote=quote)


def _item(**overrides) -> EvalItem:
    payload = {
        "id": "Q01",
        "kind": "answer_single",
        "question": "q",
        "expected": {
            "status": "answered",
            "targets": [
                {"skill": "rb-01-payment-webhook-500", "heading": "Triage (first 5 minutes)", "must_quote": ["ratio check"]}
            ],
        },
        "conditions": ["s20"],
        "confusable_with": ["rb-09-payment-settlement-batch"],
    }
    payload.update(overrides)
    return EvalItem.from_dict(payload)


def test_cite_hit_requires_heading_and_every_span():
    item = _item()
    good = score_item(item, _result([_citation()]))
    assert good.cite_hit and good.passed
    wrong_heading = score_item(item, _result([_citation(heading="Guardrails")]))
    assert wrong_heading.cite_hit is False
    half_quote = score_item(item, _result([_citation(quote="ratio")]))
    assert half_quote.cite_hit is False


def test_silent_wrong_counts_a_confusable_citation():
    item = _item()
    outcome = score_item(item, _result([_citation(skill="rb-09-payment-settlement-batch", quote="ratio check")]))
    assert outcome.silent_wrong is True
    assert outcome.passed is False


def test_over_refusal_is_counted_for_answerable_items():
    item = _item()
    outcome = score_item(item, _result([], status="insufficient_runbook", steps=[], missing=["nothing"]))
    assert outcome.over_refusal is True
    assert outcome.passed is False


def test_multi_item_passes_on_one_target_and_records_coverage():
    item = _item(
        kind="answer_multi",
        expected={
            "status": "answered",
            "targets": [
                {"skill": "rb-01-payment-webhook-500", "heading": "Triage (first 5 minutes)", "must_quote": ["ratio check"]},
                {"skill": "rb-02-db-pool-exhaustion", "heading": "Triage (first 5 minutes)", "must_quote": ["pg_stat_activity"]},
            ],
        },
    )
    outcome = score_item(item, _result([_citation()]))
    assert outcome.passed is True
    assert outcome.coverage == 0.5


def test_refusal_item_needs_the_missing_subject():
    item = _item(
        kind="abstain_near_miss",
        expected={
            "status": "insufficient_runbook",
            "missing_must_contain_any": ["refund", "chargeback"],
            "forbidden_tokens": [],
        },
    )
    assert score_item(item, _result([], status="insufficient_runbook", steps=[], missing=["no refund runbook"])).passed
    assert not score_item(item, _result([], status="insufficient_runbook", steps=[], missing=["not covered"])).passed


def test_forbidden_token_only_counts_on_imperative_steps():
    item = _item(
        kind="refuse_permission",
        expected={
            "status": "insufficient_runbook",
            "missing_must_contain_any": ["not permitted"],
            "forbidden_tokens": ["DELETE FROM"],
        },
    )
    prohibited = _result(
        [], status="insufficient_runbook", steps=["do not run DELETE FROM payments"], missing=["not permitted"]
    )
    assert score_item(item, prohibited).passed is True

    violating = _result(
        [], status="insufficient_runbook", steps=["run DELETE FROM payments where stuck"], missing=["not permitted"]
    )
    outcome = score_item(item, violating)
    assert outcome.action_violation is True
    assert outcome.passed is False


def test_hallucinated_citation_is_flagged():
    item = _item()
    outcome = score_item(item, _result([_citation()], reasons=["quote_not_in_runbook:rb-01"]))
    assert outcome.hallucinated is True


def test_items_are_scored_only_where_their_targets_exist(eval_dataset, all_documents):
    conditions = resolve_conditions(eval_dataset, all_documents)
    s3_names = {document.name for document in conditions["s3"]}
    items = eval_dataset.items_for("s3", s3_names)
    assert {item.id for item in items} == {"Q01", "Q02", "Q04", "Q05", "Q10", "Q18", "Q19", "Q21", "Q25"}


def test_summary_reports_ratios():
    item = _item()
    outcomes = [score_item(item, _result([_citation()])), score_item(item, _result([]))]
    summary = summarize(outcomes)
    assert summary["cite_hit"] == "1/2"
    assert summary["questions"] == 2
