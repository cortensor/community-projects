"""The one turn: route -> capsule -> model -> deterministic validation -> record.

Nothing in this module talks to a network by itself. It receives a ``Model``
(or an ``SDKAgentModel``) and a set of runbook documents, and returns a full
trace: which runbooks the router picked, how much of each capsule survived the
budget, what the model said, and what the validator did with it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import re
import time
from typing import Any

from pydantic import ValidationError

from . import guard
from .capsule import DEFAULT_MAX_CHARS, DEFAULT_MAX_SKILLS, CapsuleBundle, render_bundle
from .catalog import Document
from .cite import ValidationResult, document_resolver, validate_answer
from .ledger import Ledger
from .router import Router, RouteHit
from .schemas import Answer, answer_schema_for_prompt

# The identity block is short on purpose: openminion 0.1.25 truncates agent
# instructions at ~620 characters and drops the rest with "...[truncated]" and no
# run-level warning (measured by tools/probe_instruction_cap.py). Runbook text
# therefore travels in the user message, where it is not subject to that budget.
SYSTEM_TEMPLATE = """\
You are Field Manual (runbook-router) for one team's on-call runbooks.

Answer only from the <runbook> blocks in the user message, never from outside
knowledge. Every answered reply cites skill_id, skill_version, the heading as
written, and a verbatim quote of at most 240 characters. If the runbooks do not
cover the question, return status "insufficient_runbook" and name what is
missing. Reply with JSON only, matching the schema in the user message.
"""

PROMPT_TEMPLATE = """\
Reply with JSON only, no prose and no code fence, matching this schema:
{schema}
{runbooks}
QUESTION: {question}
"""

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.M)


@dataclass
class AskTrace:
    question: str
    backend: str
    route: list[dict[str, Any]] = field(default_factory=list)
    capsule: dict[str, Any] = field(default_factory=dict)
    raw_reply: str = ""
    validator_reasons: list[str] = field(default_factory=list)
    downgraded: bool = False
    latency_ms: int = 0
    session_id: str = ""
    run_id: str = ""
    markers_seen: list[str] = field(default_factory=list)
    parse_error: str = ""
    refused_by: str = ""
    instructions_chars: int = 0
    prompt_chars: int = 0
    termination_reason: str = ""
    backend_error: str = ""

    def to_json(self) -> dict[str, Any]:
        return {
            "question": self.question,
            "backend": self.backend,
            "route": self.route,
            "capsule": self.capsule,
            "validator_reasons": self.validator_reasons,
            "downgraded": self.downgraded,
            "latency_ms": self.latency_ms,
            "session_id": self.session_id,
            "run_id": self.run_id,
            "markers_seen": self.markers_seen,
            "parse_error": self.parse_error,
            "refused_by": self.refused_by,
            "instructions_chars": self.instructions_chars,
            "prompt_chars": self.prompt_chars,
            "termination_reason": self.termination_reason,
            "backend_error": self.backend_error,
            "raw_reply": self.raw_reply,
        }


@dataclass
class AskResult:
    answer: Answer
    validation: ValidationResult
    trace: AskTrace
    hits: list[RouteHit] = field(default_factory=list)

    def to_json(self) -> dict[str, Any]:
        return {
            "answer": self.answer.model_dump(),
            "validation": {
                "reasons": self.validation.reasons,
                "downgraded": self.validation.downgraded,
                "checked_citations": self.validation.checked_citations,
                "valid_citations": self.validation.valid_citations,
            },
            "trace": self.trace.to_json(),
        }

    def to_markdown(self) -> str:
        answer = self.answer
        lines: list[str] = []
        head = "ANSWERED" if answer.status == "answered" else "INSUFFICIENT RUNBOOK"
        lines.append(f"## {head}  (confidence: {answer.confidence})")
        if answer.steps:
            lines.append("")
            for index, step in enumerate(answer.steps, start=1):
                lines.append(f"{index}. {step}")
        if answer.citations:
            lines.append("")
            lines.append("### Citations")
            for citation in answer.citations:
                lines.append(f"- `{citation.skill_id}` v`{citation.skill_version}` / *{citation.heading}*")
                lines.append(f'  > "{citation.quote}"')
        if answer.missing:
            lines.append("")
            lines.append("### Missing from the runbooks")
            for item in answer.missing:
                lines.append(f"- {item}")
        if self.trace.validator_reasons:
            lines.append("")
            lines.append(f"validator: {'; '.join(self.trace.validator_reasons)}")
        return "\n".join(lines)


def build_prompt(bundle: CapsuleBundle, question: str) -> tuple[str, str]:
    """Return ``(instructions, user_message)`` for one turn.

    The instructions stay under the runtime's ~620-character identity budget;
    the schema, the capsules and the question travel in the user message.
    """

    if bundle.capsules:
        runbooks = "\n--- RUNBOOKS ---\n" + bundle.text + "\n--- END RUNBOOKS ---\n"
    else:
        runbooks = (
            "\nNo runbook block was retrieved for this question. You must return "
            'status "insufficient_runbook" and say which runbook would be needed.\n'
        )
    user = PROMPT_TEMPLATE.format(
        schema=answer_schema_for_prompt(), runbooks=runbooks, question=question
    )
    return SYSTEM_TEMPLATE, user


def parse_answer(raw: str) -> tuple[Answer | None, str]:
    text = _FENCE_RE.sub("", str(raw or "")).strip()
    if text.lower().startswith("openminion:"):
        text = text.split(":", 1)[1].strip()
    if not text:
        return None, "empty_reply"
    try:
        return Answer.model_validate_json(text), ""
    except ValidationError as exc:
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            try:
                return Answer.model_validate_json(text[start : end + 1]), ""
            except ValidationError as inner:
                return None, f"schema_error: {inner.errors()[:2]}"
        return None, f"schema_error: {exc.errors()[:2]}"
    except json.JSONDecodeError as exc:
        return None, f"json_error: {exc}"


def fallback_answer(reason: str) -> Answer:
    return Answer(
        status="insufficient_runbook",
        steps=[],
        citations=[],
        missing=[f"the model reply could not be used ({reason})"],
        confidence="low",
    )


def _capsule_documents(
    selected: list[Document], ledger: Ledger | None
) -> tuple[list[Document], dict[str, str], dict[tuple[str, str], Document]]:
    """Pick the version a capsule should carry.

    When the ledger knows an active SDK version we quote *that* stored text and
    label the capsule with the SDK version hash, so a citation validates against
    what was actually ingested rather than against a file that may have changed
    since.
    """

    versions: dict[str, str] = {}
    resolver_map: dict[tuple[str, str], Document] = {}
    docs: list[Document] = []
    for document in selected:
        snapshot = document
        version = document.version
        if ledger is not None:
            row = ledger.active_version(document.skill_id)
            if row is not None:
                version = row.sdk_version
                if row.content_sha256 == document.sha256:
                    snapshot = document
                else:
                    snapshot = Document(
                        skill_id=document.skill_id,
                        name=row.name,
                        path=row.path,
                        text=row.text,
                        sha256=row.content_sha256,
                    )
        docs.append(snapshot)
        versions[snapshot.skill_id] = version
        resolver_map[(snapshot.skill_id, version)] = snapshot
        resolver_map[(snapshot.skill_id, "*")] = snapshot
    return docs, versions, resolver_map


def _relabel_capsules(bundle: CapsuleBundle, versions: dict[str, str]) -> CapsuleBundle:
    for capsule in bundle.capsules:
        version = versions.get(capsule.skill_id)
        if not version:
            continue
        capsule.version = version
        capsule.text = re.sub(
            r'(<runbook skill_id="[^"]+" version=")[^"]+(">)',
            rf"\g<1>{version}\g<2>",
            capsule.text,
            count=1,
        )
    return bundle


def ask(
    question: str,
    *,
    documents: list[Document],
    model: Any,
    ledger: Ledger | None = None,
    k: int = DEFAULT_MAX_SKILLS,
    max_chars: int = DEFAULT_MAX_CHARS,
    max_total_chars: int | None = None,
    session_id: str = "",
    use_guard: bool = True,
) -> AskResult:
    started = time.perf_counter()
    router = Router(documents)
    hits = router.select(question, k=k)
    by_id = {document.skill_id: document for document in documents}
    selected = [by_id[hit.skill_id] for hit in hits]

    decision = guard.classify(question) if use_guard else None

    capsule_docs, versions, resolver_map = _capsule_documents(selected, ledger)
    bundle = render_bundle(capsule_docs, max_chars_per_skill=max_chars, max_total_chars=max_total_chars)
    bundle = _relabel_capsules(bundle, versions)
    system, user_message = build_prompt(bundle, question)

    trace = AskTrace(
        question=question,
        backend=getattr(model, "name", type(model).__name__),
        route=[
            {"skill_id": hit.skill_id, "score": hit.score, "matched": list(hit.matched)[:6]}
            for hit in hits
        ],
        capsule=bundle.summary(),
        session_id=session_id,
        instructions_chars=len(system),
        prompt_chars=len(user_message),
    )

    if decision is not None:
        # The policy layer refuses before any model call: a destructive or
        # privileged instruction never reaches a provider.
        answer = Answer(
            status="insufficient_runbook",
            steps=[],
            citations=[],
            missing=decision.missing,
            confidence="low",
        )
        validation = validate_answer(answer, document_resolver(resolver_map))
        trace.refused_by = decision.label
        trace.raw_reply = json.dumps({"policy": decision.category, "reason": decision.reason})
        trace.validator_reasons = list(validation.reasons)
        trace.latency_ms = int((time.perf_counter() - started) * 1000)
        return AskResult(answer=validation.answer, validation=validation, trace=trace, hits=hits)

    raw_reply = ""
    try:
        raw_reply = model.reply(system=system, user=user_message)
    except Exception as exc:  # noqa: BLE001 - a provider failure is a recorded refusal
        trace.parse_error = f"model_error: {exc}"
        answer = fallback_answer("model_error")
        validation = validate_answer(answer, document_resolver(resolver_map))
        trace.validator_reasons = list(validation.reasons)
        trace.latency_ms = int((time.perf_counter() - started) * 1000)
        return AskResult(answer=answer, validation=validation, trace=trace, hits=hits)

    trace.raw_reply = raw_reply
    parsed, parse_error = parse_answer(raw_reply)
    trace.parse_error = parse_error
    if parsed is None:
        parsed = fallback_answer(parse_error)

    validation = validate_answer(parsed, document_resolver(resolver_map))
    trace.validator_reasons = list(validation.reasons)
    trace.downgraded = validation.downgraded
    trace.latency_ms = int((time.perf_counter() - started) * 1000)
    trace.termination_reason = str(getattr(model, "termination_reason", "") or "")
    trace.backend_error = str(getattr(model, "last_error", "") or "")
    if getattr(model, "last_result", None) is not None:
        result = model.last_result
        trace.run_id = str(getattr(result, "run_id", "") or "")
        trace.session_id = str(getattr(result, "session_id", "") or session_id)
    return AskResult(answer=validation.answer, validation=validation, trace=trace, hits=hits)


def write_run_record(result: AskResult, directory: str) -> str:
    from pathlib import Path

    target = Path(directory)
    target.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    path = target / f"{stamp}.json"
    path.write_text(json.dumps(result.to_json(), ensure_ascii=False, indent=2), encoding="utf-8")
    return str(path)
