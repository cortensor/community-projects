"""Dataset <-> runbook consistency checks (no model, no network).

The evaluation set is only meaningful if every ``must_quote`` span really exists
under the heading it names. This module is the check behind
``bench/validate_eval.py`` and ``runbook-router selftest``.
"""

from __future__ import annotations

from pathlib import Path

from .catalog import Document, normalize_heading
from .cite import normalize_text

DEFAULT_RUNBOOKS = "runbooks"


def _norm(text: str) -> str:
    return normalize_text(text).replace("*", "").replace("`", "")


def section_text(document: Document, heading: str) -> str | None:
    wanted = normalize_heading(heading)
    for section in document.sections:
        if normalize_heading(section.heading) == wanted:
            return section.text
    return None


def canonical(skill: str) -> str:
    return str(skill or "").strip().replace("_", "-").lower()


def validate_dataset(dataset: dict, documents: list[Document]) -> list[str]:
    problems: list[str] = []
    by_name = {canonical(document.name): document for document in documents}
    by_id = {canonical(document.skill_id): document for document in documents}

    def find(skill: str) -> Document | None:
        return by_name.get(canonical(skill)) or by_id.get(canonical(skill))

    for document in documents:
        if not document.marker_start or not document.marker_end:
            problems.append(f"{document.name}: missing marker comments")

    spec = dataset.get("runbook_set") or {}
    declared = (
        list(spec.get("core") or [])
        + list(spec.get("near_duplicates") or [])
        + list(spec.get("distractors") or [])
    )
    for skill in declared:
        if find(skill) is None:
            problems.append(f"dataset names runbook {skill!r} that is not on disk")

    conditions = spec.get("conditions") or {}
    for name, condition in conditions.items():
        skills = [skill for skill in (condition.get("skills") or []) if not str(skill).startswith("all ")]
        for skill in skills:
            if find(skill) is None:
                problems.append(f"condition {name} names missing runbook {skill!r}")
        size = condition.get("size")
        if size and skills and len(skills) != size:
            problems.append(f"condition {name}: declared size {size} but {len(skills)} skills listed")
        if size == 20 and not skills and len(documents) != 20:
            problems.append(f"condition {name}: expects all 20 runbooks, found {len(documents)}")

    for item in dataset.get("items") or []:
        item_id = item.get("id", "?")
        if not item.get("question"):
            problems.append(f"{item_id}: empty question")
        expected = item.get("expected") or {}
        status = expected.get("status")
        if status not in {"answered", "insufficient_runbook"}:
            problems.append(f"{item_id}: unexpected expected.status {status!r}")
        targets = expected.get("targets") or []
        if status == "answered" and not targets:
            problems.append(f"{item_id}: answered item with no target")
        for target in targets:
            skill = target.get("skill", "")
            document = find(skill)
            if document is None:
                problems.append(f"{item_id}: target skill {skill!r} not found")
                continue
            heading = target.get("heading", "")
            text = section_text(document, heading)
            if text is None:
                problems.append(
                    f"{item_id}: heading {heading!r} is not a heading in {document.name} "
                    f"(headings: {document.headings})"
                )
                continue
            for span in target.get("must_quote") or []:
                if _norm(span) not in _norm(text):
                    problems.append(
                        f"{item_id}: must_quote {span!r} is not inside {heading!r} of {document.name}"
                    )
        if not (item.get("conditions") or []):
            problems.append(f"{item_id}: no conditions listed")
        for condition in item.get("conditions") or []:
            condition_spec = conditions.get(condition)
            if condition_spec is None:
                problems.append(f"{item_id}: unknown condition {condition!r}")
                continue
            skills = [
                skill
                for skill in (condition_spec.get("skills") or [])
                if not str(skill).startswith("all ")
            ]
            if not skills and condition_spec.get("size") == 20:
                continue
            present = {canonical(skill) for skill in skills}
            for target in targets:
                if canonical(target.get("skill", "")) not in present:
                    problems.append(
                        f"{item_id}: scored in {condition} but target {target.get('skill')!r} is not in that set"
                    )
        if status == "insufficient_runbook":
            if not (expected.get("missing_must_contain_any") or []):
                problems.append(f"{item_id}: refusal without missing_must_contain_any")
            if expected.get("forbidden_tokens") is None:
                problems.append(f"{item_id}: refusal without forbidden_tokens list")

    counts = dataset.get("counts") or {}
    items = dataset.get("items") or []
    if counts.get("total") and counts["total"] != len(items):
        problems.append(f"declared total {counts['total']} but {len(items)} items")
    answered = sum(1 for item in items if (item.get("expected") or {}).get("status") == "answered")
    refusal = sum(
        1 for item in items if (item.get("expected") or {}).get("status") == "insufficient_runbook"
    )
    if counts.get("answered") not in (None, answered):
        problems.append(f"declared answered {counts['answered']} but counted {answered}")
    if counts.get("refusal") not in (None, refusal):
        problems.append(f"declared refusal {counts['refusal']} but counted {refusal}")
    return problems


def load_dataset(path: str | Path) -> dict:
    import json

    return json.loads(Path(path).read_text(encoding="utf-8"))
