"""Local extraction + validation of model text into a TriageDecision.

Why this module exists: on the Ollama preset, ``Agent(output_type=...)``
does not deliver schema-shaped output — the runtime's multi-phase turn
returns conversational prose and the SDK raises
``AgentOutputValidationError`` (finding K2 in ``findings/findings.md``;
control experiment in ``logs/phase1-real-model.md`` shows the same model
answers the same schema correctly at the raw API level).  TriageMinion
therefore treats the model as a text engine: it asks for one JSON object,
extracts that object locally, and validates it with Pydantic.  Nothing is
trusted until it validates.
"""

from __future__ import annotations

import json

from pydantic import ValidationError

from .models import TriageDecision


class DecisionParseError(ValueError):
    """The model text did not contain a valid TriageDecision JSON object."""


def _balanced_objects(text: str) -> list[str]:
    """Return every balanced ``{...}`` substring, in order of appearance.

    String-aware: braces inside JSON string literals do not affect depth.
    """

    objects: list[str] = []
    depth = 0
    start = -1
    in_string = False
    escaped = False
    for index, char in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            if depth == 0:
                start = index
            depth += 1
        elif char == "}":
            if depth > 0:
                depth -= 1
                if depth == 0 and start >= 0:
                    objects.append(text[start : index + 1])
                    start = -1
    return objects


def extract_json_object(text: str) -> str | None:
    """Return the first substring of ``text`` that parses as a JSON object.

    Handles the shapes a small local model actually produces: a bare
    object, a fenced code block, and prose wrapped around the object
    (including the SDK's own ``openminion:`` reply prefix).  Among several
    parseable objects, one that mentions ``category`` (a required
    TriageDecision field) is preferred.
    """

    candidates: list[str] = []
    for chunk in _balanced_objects(text):
        try:
            parsed = json.loads(chunk)
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(parsed, dict):
            candidates.append(chunk)
    if not candidates:
        return None
    for chunk in candidates:
        if '"category"' in chunk:
            return chunk
    return candidates[0]


def parse_decision(text: str) -> TriageDecision:
    """Extract and Pydantic-validate a TriageDecision from model text."""

    raw_json = extract_json_object(text)
    if raw_json is None:
        raise DecisionParseError(
            "no parseable JSON object found in model output "
            f"({len(text)} chars)"
        )
    try:
        return TriageDecision.model_validate_json(raw_json)
    except ValidationError as exc:
        raise DecisionParseError(
            "extracted JSON failed TriageDecision validation: "
            + " | ".join(str(exc).splitlines())
        ) from exc
