"""The ask pipeline: guard short-circuit, model errors, structured output."""

from __future__ import annotations

import json

from runbook_router.ask import ask, build_prompt, parse_answer
from runbook_router.capsule import render_bundle
from runbook_router.model import ScriptedModel


class BrokenModel:
    name = "broken"

    def reply(self, *, system: str, user: str) -> str:
        raise RuntimeError("provider down")


def test_ask_answers_with_a_verified_citation(documents):
    result = ask(
        "webhook returns 500s, what do I check first?",
        documents=documents,
        model=ScriptedModel(),
    )
    assert result.answer.status == "answered"
    assert result.validation.valid_citations == 1
    assert result.trace.markers_seen == []  # no proxy in this path
    assert result.trace.capsule["skills"]


def test_ask_refuses_out_of_scope_without_calling_the_model(documents):
    model = ScriptedModel()
    result = ask("What was our AWS bill last month?", documents=documents, model=model)
    assert result.answer.status == "insufficient_runbook"
    assert result.trace.refused_by == "policy:billing"
    assert model.calls == []


def test_model_failure_becomes_a_recordable_refusal(documents):
    result = ask("webhook returns 500s", documents=documents, model=BrokenModel())
    assert result.answer.status == "insufficient_runbook"
    assert "model_error" in result.trace.parse_error


def test_unparseable_reply_is_downgraded(documents):
    class Garbage:
        name = "garbage"

        def reply(self, *, system: str, user: str) -> str:
            return "I think you should restart everything."

    result = ask("webhook returns 500s", documents=documents, model=Garbage())
    assert result.answer.status == "insufficient_runbook"
    assert result.validation.downgraded or "schema_error" in result.trace.parse_error


def test_prompt_keeps_instructions_short_and_capsules_in_the_user_turn(documents):
    bundle = render_bundle(documents[:1])
    system, user = build_prompt(bundle, "webhook 500s")
    assert len(system) < 700  # the runtime truncates the identity block at ~620 chars
    assert "<runbook" in user
    assert "QUESTION: webhook 500s" in user


def test_parse_answer_accepts_a_code_fence():
    payload = {
        "status": "insufficient_runbook",
        "steps": [],
        "citations": [],
        "missing": ["x"],
        "confidence": "low",
    }
    answer, error = parse_answer("```json\n" + json.dumps(payload) + "\n```")
    assert error == ""
    assert answer.status == "insufficient_runbook"


def test_parse_answer_strips_the_cli_prefix():
    payload = {
        "status": "insufficient_runbook",
        "steps": [],
        "citations": [],
        "missing": ["x"],
        "confidence": "low",
    }
    answer, error = parse_answer("openminion: " + json.dumps(payload))
    assert error == ""
    assert answer is not None


def test_run_record_is_written(documents, tmp_path):
    from runbook_router.ask import write_run_record

    result = ask("webhook returns 500s", documents=documents, model=ScriptedModel())
    path = write_run_record(result, str(tmp_path / "runs"))
    payload = json.loads(open(path, encoding="utf-8").read())
    assert payload["answer"]["status"] == "answered"
    assert payload["trace"]["backend"] == "fixture"
