"""Deterministic verdicts used when no model key is configured.

The SQL still runs on a real SQLite copy. This module only writes the
plain-language verdict and selects the down-migration that was shipped
with the fixture (or pasted by the operator).
"""

from __future__ import annotations

from typing import Any

from dryundo.engine import classify, irreversible_steps


def _column_phrase(diff: dict[str, Any] | None) -> str:
    dropped = (diff or {}).get("columns_dropped") or []
    if not dropped:
        return ""
    parts = [
        f"{item['table']}.{item['column']} ({item['non_null_lost']} non-null)"
        for item in dropped
    ]
    return ", ".join(parts)


def rule_notes(rules: list[str], diff: dict[str, Any] | None) -> tuple[list[str], list[str]]:
    """Return (cited rule texts, sentences that quote them)."""

    cited: list[str] = []
    sentences: list[str] = []
    dropped = [
        item
        for item in ((diff or {}).get("columns_dropped") or [])
        if int(item.get("non_null_lost") or 0) > 0
    ]
    for rule in rules:
        if "never drop" not in rule.lower():
            cited.append(rule)
            sentences.append(f'Session rule "{rule}" is remembered for this project.')
            continue
        cited.append(rule)
        if dropped:
            columns = ", ".join(
                f"{item['table']}.{item['column']} ({item['non_null_lost']} non-null values)"
                for item in dropped
            )
            sentences.append(
                f'Session rule "{rule}" is in force for this project session. '
                f"This migration drops {columns}."
            )
        else:
            sentences.append(
                f'Session rule "{rule}" is remembered from this project session. '
                "This migration does not drop a column that still has data."
            )
    return cited, sentences


def summarize(
    *,
    diff: dict[str, Any] | None,
    rollback: dict[str, Any],
    up_error: str | None,
    verdict: str,
) -> str:
    if up_error:
        return (
            f"The up-migration failed on the copy: {up_error}. "
            "The real database was not changed."
        )
    status = rollback.get("status")
    if status == "DOWN_FAILED":
        return (
            "The down-migration failed on a fresh copy "
            f"({rollback.get('error')}). Rollback is not proven."
        )
    if status == "NO_DOWN":
        return "No down-migration was provided, so the checksum proof did not run."
    losing = int((diff or {}).get("rows_losing_data") or 0)
    changed = int((diff or {}).get("rows_changed") or 0)
    fk = int((diff or {}).get("fk_violations") or 0)
    columns = _column_phrase(diff)
    if verdict == "safe":
        return (
            "The copy finished with no stored values lost, and the down-migration "
            "restored the schema and every row (MATCH)."
        )
    if verdict == "irreversible" and (diff or {}).get("aggregation"):
        return (
            f"The migration collapses detail into a smaller table ({losing} source rows "
            "do not come back). The checksum after down does not match (MISMATCH)."
        )
    if verdict == "irreversible" and losing == 0 and not fk:
        return (
            "The up-migration itself loses no rows, but the down-migration does not "
            "restore the original checksum (MISMATCH)."
        )
    match_sentence = (
        "The down-migration restored the checksum (MATCH)."
        if rollback.get("match")
        else "The down-migration does not restore the checksum (MISMATCH)."
    )
    parts = [f"The up-migration would affect {losing} rows that lose a stored value."]
    if columns:
        parts.append(f"Dropped columns: {columns}.")
    if fk:
        parts.append(f"foreign_key_check reported {fk} violation(s).")
    if changed and changed != losing:
        parts.append(f"{changed} surviving rows also changed a value.")
    parts.append(match_sentence)
    return " ".join(parts)


def build_verdict(
    *,
    migration_id: str,
    diff: dict[str, Any] | None,
    rollback: dict[str, Any],
    up_error: str | None,
    rules: list[str],
) -> dict[str, Any]:
    verdict = classify(diff, rollback, up_error)
    cited, sentences = rule_notes(rules, diff)
    summary = summarize(diff=diff, rollback=rollback, up_error=up_error, verdict=verdict)
    if sentences:
        summary = summary + " " + " ".join(sentences)
    columns = [
        f"{item['table']}.{item['column']}"
        for item in ((diff or {}).get("columns_dropped") or [])
    ]
    return {
        "migration_id": migration_id,
        "verdict": verdict,
        "rows_losing_data": int((diff or {}).get("rows_losing_data") or 0),
        "rows_changed": int((diff or {}).get("rows_changed") or 0),
        "columns_dropped": columns,
        "irreversible_steps": irreversible_steps(diff, rollback),
        "rollback_checksum_match": bool(rollback.get("match")),
        "summary": summary,
        "author": "replay",
        "cited_rules": cited,
        "rollback_status": rollback.get("status"),
    }
