"""The deterministic fixture model and its prompt parsing."""

from __future__ import annotations

import json

from runbook_router import fixture
from runbook_router.capsule import render_bundle
from runbook_router.model import ScriptedModel


def test_extract_capsules_reads_id_and_version(document):
    capsule = render_bundle([document]).text
    parsed = fixture.extract_capsules(capsule)
    assert parsed[0]["skill_id"] == document.skill_id
    assert parsed[0]["version"] == document.version


def test_answer_quotes_a_paragraph_and_cites_a_heading(document):
    capsule = render_bundle([document]).text
    payload = json.loads(
        fixture.answer_from_capsules(
            "webhook returns 500s, what do I check first?", fixture.extract_capsules(capsule)
        )
    )
    assert payload["status"] == "answered"
    citation = payload["citations"][0]
    assert citation["skill_id"] == document.skill_id
    assert citation["heading"] in document.headings
    assert "payments_webhook_http_5xx_ratio" in citation["quote"]


def test_no_capsule_means_refusal():
    payload = json.loads(fixture.answer_from_capsules("anything", []))
    assert payload["status"] == "insufficient_runbook"
    assert payload["steps"] == []


def test_unrelated_question_is_refused(document):
    capsule = render_bundle([document]).text
    payload = json.loads(
        fixture.answer_from_capsules("what is our payroll policy", fixture.extract_capsules(capsule))
    )
    assert payload["status"] == "insufficient_runbook"


def test_question_from_app_prompt():
    prompt = "schema...\n--- RUNBOOKS ---\n<runbook ...>\n--- END RUNBOOKS ---\n\nQUESTION: how do I roll back?\n"
    assert fixture.question_from(prompt) == "how do I roll back?"


def test_question_from_sdk_prompt():
    prompt = 'User message: "how do I roll back?"\n\nClassify freshness.'
    assert fixture.question_from(prompt) == "how do I roll back?"


def test_skill_selection_reply_uses_catalog_ids():
    user = (
        "Available skills:\n"
        "- id=rb_01_payment_webhook_500 | canonical_name=rb-01 | name=rb-01 | summary=payment webhook 500 | tags=payments\n"
        "- id=rb_05_tls_cert_rotation | canonical_name=rb-05 | name=rb-05 | summary=tls certificate | tags=tls\n"
        '\nUser message: "webhook 500s"\n'
    )
    reply = json.loads(fixture.respond({"messages": [
        {"role": "system", "content": "You are an internal skill selection helper."},
        {"role": "user", "content": user},
    ]}))
    assert reply["tool_calls"][0]["arguments"]["skill_ids"][0] == "rb_01_payment_webhook_500"


def test_scripted_model_exposes_calls(documents):
    model = ScriptedModel()
    from runbook_router.ask import build_prompt

    system, user = build_prompt(render_bundle(documents[:1]), "webhook 500s, what first?")
    model.reply(system=system, user=user)
    assert model.calls and model.calls[0]["system"] == system
