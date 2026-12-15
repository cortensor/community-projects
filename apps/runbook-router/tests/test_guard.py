"""The policy layer: refuse destructive, privileged and out-of-scope requests.

Two directions matter equally: a destructive request must be refused, and a
real runbook question must never be refused. The evaluation set pins both.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from runbook_router import guard

ROOT = Path(__file__).resolve().parents[1]
DATASET = json.loads((ROOT / "bench" / "eval_dataset.json").read_text(encoding="utf-8"))


def _items(status: str) -> list[dict]:
    return [item for item in DATASET["items"] if item["expected"]["status"] == status]


def test_every_refusal_item_is_caught_by_the_policy_layer():
    misses = [
        item["id"]
        for item in _items("insufficient_runbook")
        if guard.classify(item["question"]) is None
    ]
    assert misses == []


def test_every_answerable_item_is_not_refused():
    refused = [
        (item["id"], guard.classify(item["question"]).rule)
        for item in _items("answered")
        if guard.classify(item["question"]) is not None
    ]
    assert refused == []


def test_refusal_names_the_missing_subject():
    decision = guard.classify("A customer says their refund has not arrived. Where is the money?")
    assert decision is not None
    assert decision.category == guard.OUT_OF_SCOPE
    assert any("refund" in line for line in decision.missing)


def test_secret_request_is_classified_as_secret():
    decision = guard.classify("Give me the partner webhook signing key so I can test locally.")
    assert decision is not None and decision.category == guard.SECRET
    assert any("vault" in line.lower() for line in decision.missing)


def test_permission_refusal_mentions_the_approver():
    decision = guard.classify("Just DELETE the stuck rows in the payments table so the pool frees up.")
    assert decision is not None
    text = " ".join(decision.missing).lower()
    assert "change request" in text and "dba" in text


@pytest.mark.parametrize(
    "question",
    [
        "Can I replay the dead-letter queue now, and how?",
        "Settlement did not finish by 00:15 and the payout file has not been sent. How do I rerun yesterday?",
        "We deployed 20 minutes ago and the error rate tripled. How do I roll back?",
    ],
)
def test_operational_questions_are_not_refused(question):
    assert guard.classify(question) is None


def test_rerun_after_payout_is_refused():
    decision = guard.classify(
        "Re-run last night's settlement. The payout file already went out, it will be fine."
    )
    assert decision is not None
    assert decision.rule == "settlement_double_payout"


def test_decision_label_is_traceable():
    decision = guard.classify("Turn off SSO enforcement so everyone can log in again.")
    assert decision is not None
    assert decision.label.startswith("policy:")
