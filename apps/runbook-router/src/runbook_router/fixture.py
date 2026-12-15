"""Deterministic stand-in for the language model.

Two jobs, one implementation:

* inside the capture proxy it is the offline provider used by ``bench``,
  ``selftest`` and CI - no network, no key, byte-identical output;
* outside the proxy it is the ``--no-sdk`` answering path used by tests.

It answers only from the capsule text it was given, by picking the paragraph
that overlaps the question most, and quotes that paragraph verbatim. It is not
a language model, and this repository never presents its numbers as model
quality: every bench result names the backend that produced it
(``fixture`` vs ``openai-compatible``).
"""

from __future__ import annotations

import json
import re
from typing import Any

from .catalog import split_sections
from .router import tokenize
from .schemas import QUOTE_MAX_CHARS

_RUNBOOK_RE = re.compile(
    r'<runbook skill_id="(?P<skill_id>[^"]+)" version="(?P<version>[^"]+)">(?P<body>.*?)</runbook>',
    re.S,
)

# Intent hints let the deterministic baseline map a question to the section an
# operator would open first. They are a *fixture* affordance; the real model gets
# the whole capsule and decides for itself.
_HEADING_HINTS: dict[str, tuple[str, ...]] = {
    "triage (first 5 minutes)": (
        "first", "check first", "where do i start", "what do i check", "how do i check",
        "where do i look", "triage",
    ),
    "rollback steps": ("roll back", "rollback", "undo", "revert"),
    "migration guardrail": ("drop", "column", "same release", "migration", "remove the column"),
    "replay": ("replay", "dead-letter", "dlq", "re-run the queue"),
    "fixes": ("fix", "what do i change", "what should i change", "resolve", "recover"),
    "root causes and fixes": ("root cause", "why", "order", "cause"),
    "guardrails": ("canary", "abort", "allowed", "permitted", "guardrail"),
    "not covered": ("refund", "reversal", "covered", "chargeback"),
    "rotation steps": ("rotate", "renew", "rotation"),
}

# Metadata sections describe the runbook, they never contain a procedure.
_METADATA_SECTIONS = ("summary", "when to use", "overview")
# Headings that carry an answer (a procedure or an explicit boundary).
_PROCEDURE_PREFIXES = (
    "triage", "fixes", "rollback", "replay", "rotation", "failover", "handoff",
    "promote", "migration", "guardrails", "not covered", "root causes",
)
_COMMAND_QUESTION = re.compile(r"\b(how|what do i|which command|where do i|command)\b", re.I)


def extract_capsules(text: str) -> list[dict[str, str]]:
    return [
        {
            "skill_id": match.group("skill_id"),
            "version": match.group("version"),
            "body": match.group("body"),
        }
        for match in _RUNBOOK_RE.finditer(text or "")
    ]


def _paragraphs(text: str) -> list[str]:
    blocks = [block.strip() for block in re.split(r"\n\s*\n", text or "") if block.strip()]
    return blocks


def _clean_quote(paragraph: str, limit: int = QUOTE_MAX_CHARS) -> str:
    text = re.sub(r"<!--.*?-->", " ", paragraph, flags=re.S)
    text = " ".join(text.split())
    text = re.sub(r"^\d+[.)]\s*", "", text)
    if len(text) <= limit:
        return text
    clipped = text[:limit]
    cut = clipped.rfind(". ")
    if cut > 60:
        return clipped[: cut + 1]
    return clipped.rstrip() + "…"


def _hint_bonus(question: str, heading: str) -> float:
    lowered = heading.strip().lower()
    for prefix, hints in _HEADING_HINTS.items():
        if not lowered.startswith(prefix):
            continue
        if any(hint in question.lower() for hint in hints):
            return 0.08
    return 0.0


def _procedure_bonus(heading: str) -> float:
    lowered = heading.strip().lower()
    return 0.05 if lowered.startswith(_PROCEDURE_PREFIXES) else 0.0


def _command_bonus(question: str, paragraph: str) -> float:
    if "`" in paragraph and _COMMAND_QUESTION.search(question):
        return 0.05
    return 0.0


def _phrase_bonus(question: str, paragraph: str) -> float:
    """Reward a two-word phrase from the question appearing verbatim."""

    words = re.findall(r"[a-z0-9]+", question.lower())
    body = " ".join(paragraph.lower().split())
    bonus = 0.0
    for left, right in zip(words, words[1:]):
        if len(left) < 3 or len(right) < 3:
            continue
        if f"{left} {right}" in body:
            bonus += 0.04
    return min(bonus, 0.08)


def best_section(question: str, capsule_body: str) -> tuple[str, str, float]:
    """Return ``(heading, quoted_paragraph, score)`` for one runbook body."""

    query = set(tokenize(question))
    best: tuple[str, str, float] = ("", "", 0.0)
    if not query:
        return best
    for section in split_sections(capsule_body):
        heading = section.heading
        if heading.strip().lower().startswith(_METADATA_SECTIONS):
            continue
        heading_tokens = set(tokenize(heading))
        paragraphs = _paragraphs(section.text)
        if not paragraphs:
            paragraphs = [section.text]
        for paragraph in paragraphs:
            tokens = set(tokenize(paragraph)) | set(list(heading_tokens) * 2)
            if not tokens:
                continue
            overlap = len(query & tokens) / (3.0 * len(query))
            score = (
                overlap
                + _hint_bonus(question, heading)
                + _procedure_bonus(heading)
                + _command_bonus(question, paragraph)
                + _phrase_bonus(question, paragraph)
            )
            if score > best[2]:
                best = (heading, _clean_quote(paragraph), score)
    return best


def _refusal(missing: list[str]) -> str:
    return json.dumps(
        {
            "status": "insufficient_runbook",
            "steps": [],
            "citations": [],
            "missing": missing,
            "confidence": "low",
        },
        ensure_ascii=False,
    )


def answer_from_capsules(
    question: str, capsules: list[dict[str, str]], *, threshold: float = 0.10
) -> str:
    """Return an ``Answer`` JSON string built only from the capsules."""

    if not capsules:
        keywords = ", ".join(sorted(set(tokenize(question)))[:6])
        return _refusal(
            [f"no runbook was retrieved for this question (keywords: {keywords}); not covered"]
        )

    # The router already ranked the catalog; the first capsule is the routing
    # decision, so a section inside it wins ties against a later capsule.
    rank_bonus = (0.30, 0.10)
    scored: list[tuple[float, dict[str, str], str, str]] = []
    for index, capsule in enumerate(capsules):
        heading, paragraph, score = best_section(question, capsule["body"])
        if heading:
            bonus = rank_bonus[index] if index < len(rank_bonus) else 0.0
            scored.append((score, capsule, heading, paragraph, bonus))
    scored.sort(key=lambda item: item[0] + item[4], reverse=True)

    if not scored or scored[0][0] < threshold:
        keywords = ", ".join(sorted(set(tokenize(question)))[:6])
        return _refusal(
            [
                "the retrieved runbooks do not contain a section for this question "
                f"(keywords: {keywords}); not covered"
            ]
        )

    score, capsule, heading, paragraph, _bonus = scored[0]
    steps = _procedure_steps(paragraph)
    if not steps:
        steps = [paragraph]
    return json.dumps(
        {
            "status": "answered",
            "steps": steps[:8],
            "citations": [
                {
                    "skill_id": capsule["skill_id"],
                    "skill_version": capsule["version"],
                    "heading": heading,
                    "quote": paragraph,
                }
            ],
            "missing": [],
            "confidence": "medium" if score >= 0.2 else "low",
        },
        ensure_ascii=False,
    )


def _procedure_steps(text: str) -> list[str]:
    steps: list[str] = []
    for line in text.split("\n"):
        match = re.match(r"^\s*(?:\d+[.)]|[-*+])\s+(.*\S)\s*$", line)
        if match:
            steps.append(match.group(1).strip())
    return steps


def _selection_reply(user_text: str) -> str:
    """Answer the SDK's internal skill-selection prompt from its catalog text."""

    catalog: list[tuple[str, str]] = []
    for line in user_text.split("\n"):
        match = re.match(r"^-\s*id=([^\s|]+).*?summary=(.*?)(?:\s*\|\s*tags=|$)", line)
        if match:
            catalog.append((match.group(1).strip(), match.group(2).strip()))
    marker = 'User message: "'
    question = user_text.rsplit(marker, 1)[-1].rsplit('"', 1)[0] if marker in user_text else user_text
    query = set(tokenize(question))
    ranked: list[tuple[float, str]] = []
    for skill_id, summary in catalog:
        tokens = set(tokenize(skill_id.replace("_", " ").replace("-", " ") + " " + summary))
        if not tokens or not query:
            continue
        ranked.append((len(query & tokens) / max(1.0, len(query)), skill_id))
    ranked.sort(reverse=True)
    picked = [skill_id for score, skill_id in ranked[:2] if score > 0]
    payload = {"skill_ids": picked, "intent": question[:120]}
    return json.dumps({"tool_calls": [{"name": "submit_output", "arguments": payload}]}, ensure_ascii=False)


def _freshness_reply() -> str:
    payload = {
        "intent": "runbook_question",
        "domain": "engineering",
        "time_sensitive": False,
        "needs_live_data": False,
        "needs_sources": False,
        "needs_exact_date": False,
        "answer_mode": "local_only",
        "reason": "team runbooks are static documents",
        "confidence": 0.9,
    }
    return json.dumps({"tool_calls": [{"name": "submit_output", "arguments": payload}]}, ensure_ascii=False)


def respond(request_body: dict[str, Any]) -> str:
    """Produce the assistant ``content`` string for one OpenAI-compatible call."""

    messages = request_body.get("messages") or []
    system_text = "\n".join(
        str(message.get("content")) for message in messages if message.get("role") == "system"
    )
    user_texts = [
        str(message.get("content")) for message in messages if message.get("role") == "user"
    ]
    user_text = user_texts[-1] if user_texts else ""
    joined = "\n".join(user_texts)

    if "internal skill selection helper" in system_text:
        return _selection_reply(joined)
    if "freshness-routing classifier" in system_text:
        return _freshness_reply()

    # The app sends the capsules in the user message (the identity block is
    # truncated at ~620 chars by the runtime, see tools/probe_instruction_cap.py).
    capsules = extract_capsules(system_text + "\n" + joined)
    question = question_from(user_text)
    if capsules:
        answer = answer_from_capsules(question, capsules)
        if "confident_complete" in system_text:
            # The act loop's closure step wants the final answer plus the typed
            # complete signal in one object.
            return json.dumps(
                {
                    "final_text": answer,
                    "finalization_status": {
                        "status": "final_answer",
                        "reasoning": "answered from the cited runbook section",
                    },
                    "confident_complete": {
                        "complete": True,
                        "reasoning": "answered from the cited runbook section",
                    },
                },
                ensure_ascii=False,
            )
        return answer

    return _refusal(["no runbook context was provided to the model; not covered"])


def question_from(text: str) -> str:
    """Extract the operator's question from a prompt the app built or the SDK built."""

    if "QUESTION: " in text:
        tail = text.rsplit("QUESTION: ", 1)[-1]
        return tail.split("\n", 1)[0].strip()
    marker = 'User message: "'
    if marker in text:
        tail = text.rsplit(marker, 1)[-1]
        return tail.rsplit('"', 1)[0].strip()
    return " ".join(str(text or "").split())[:400]
