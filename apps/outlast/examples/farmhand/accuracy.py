"""How well a provider's model reads the 30 fixture messages.

Each message is read once by the first reader, through a real OpenMinion agent turn (a
turn that fails is tried again), and the reading is compared with the events the message states. A reading that differs is
split by whether code alone would have stopped it (a missing field, or a number or a
customer that is not in the message) or whether only a second reading or the owner could.

    python -m examples.farmhand accuracy --provider groq
"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from examples.farmhand.office import agent_for, message_for
from examples.farmhand.reading import (
    Event,
    ReportDraft,
    differences,
    load_fixtures,
    problems,
    read_draft,
    tidy,
    ungrounded,
)
from outlast.agent_turn import refused_reply
from outlast.redact import scrub
from outlast.testing.quota import waited_words


def _read(text: str, fixture_id: str, timeout: float) -> ReportDraft:
    session = f"accuracy-{fixture_id}-{uuid.uuid4().hex[:8]}"
    try:
        with agent_for("read", session_id=session)() as agent:
            result = agent.run(message_for("read", text), timeout_seconds=timeout)
    except Exception as refusal:
        # A reply the typed agent refused for its shape gets the reading the office gives it.
        raw = refused_reply(refusal)
        if raw is None:
            raise
        try:
            return read_draft(raw)
        except ValueError:
            raise refusal from None
    output = result.output
    if isinstance(output, ReportDraft):
        return tidy(output)
    return read_draft(result.text) if output is None else tidy(ReportDraft.model_validate(output))


def _saved_rows(path: Path | None) -> dict[str, dict]:
    """The rows an earlier, unfinished run saved, by message id. A last line torn by a kill
    is left out, and that message is read again."""
    rows: dict[str, dict] = {}
    if path is None or not path.exists():
        return rows
    text = path.read_text()
    whole = text[: text.rfind("\n") + 1]
    if whole != text:
        path.write_text(whole)
    for line in whole.splitlines():
        row = json.loads(line)
        rows[row["id"]] = row
    return rows


def measure(profile: Any, *, limit: int | None = None, tries: int = 4, pause: float = 5.0,
            before_turn: Callable[[], object] | None = None, rows_path: Path | None = None) -> dict:
    """Read the fixtures (the first `limit` of them) with the OpenMinion home the
    environment points at, and return the counts and one row per message.

    A turn that fails is tried again, up to `tries` times with `pause` seconds between,
    so that a provider which fails often is still measured on how it reads. A message
    is "no answer" only when every try failed. No error text is kept with a key in it.

    `before_turn` is called before every try; a run uses it to wait for room in the
    provider's request allowance. The time it takes is left out of a row's seconds.

    With `rows_path`, every row is appended to that file as soon as it is measured, and a
    message that already has a reading there is not read again: a run that was stopped goes
    on from where it was when it is started again. A message an earlier run got no answer
    for is read again, so that a provider's outage is not scored as the reader's; its row
    then says how many tries came before (`earlier_tries`), and the newest row counts."""
    rows = []
    saved = _saved_rows(rows_path)
    for fixture in load_fixtures()[:limit]:
        earlier = saved.get(fixture["id"])
        if earlier is not None and earlier["outcome"] != "no_answer":
            rows.append(earlier)
            continue
        earlier_tries = earlier["tries"] if earlier is not None else 0
        expected = ReportDraft(events=[Event(**e) for e in fixture["events"]])
        row: dict[str, Any] = {"id": fixture["id"], "language": fixture["language"], "text": fixture["text"]}
        began = time.monotonic()
        draft, failure, waited = None, None, 0.0
        if earlier_tries:
            row["earlier_tries"] = earlier_tries
        for attempt in range(1, tries + 1):
            row["tries"] = earlier_tries + attempt
            if before_turn is not None:
                at = time.monotonic()
                before_turn()
                waited += time.monotonic() - at
            try:
                draft = _read(fixture["text"], fixture["id"], profile.turn_timeout)
                break
            except Exception as exc:  # a failed turn is a result here, not an error of the measurement
                failure = exc
                if attempt < tries:
                    time.sleep(pause)
        if draft is None:
            row.update(outcome="no_answer", error_type=type(failure).__name__, error=scrub(str(failure))[:200])
        else:
            differ = differences(draft, expected)
            stops = problems(draft) + ungrounded(draft, fixture["text"])
            row.update(
                outcome="different" if differ else "exact",
                reading=draft.model_dump(exclude_none=True)["events"],
                differences=differ,
                ungrounded=ungrounded(draft, fixture["text"]),
                stopped_by_code=bool(stops) if differ else None,
            )
        row["seconds"] = round(time.monotonic() - began - waited, 3)
        row["quota_wait"] = round(waited, 3)
        rows.append(row)
        if rows_path is not None:
            with rows_path.open("a") as log:
                log.write(json.dumps(row, ensure_ascii=False) + "\n")
    languages: dict[str, dict[str, int]] = {}
    for row in rows:
        counts = languages.setdefault(row["language"], {"messages": 0, "exact": 0})
        counts["messages"] += 1
        counts["exact"] += row["outcome"] == "exact"
    different = [row for row in rows if row["outcome"] == "different"]
    return {
        "provider": profile.name,
        "label": profile.label,
        "model": profile.model,
        "messages": len(rows),
        "exact": sum(1 for row in rows if row["outcome"] == "exact"),
        "different": len(different),
        "no_answer": sum(1 for row in rows if row["outcome"] == "no_answer"),
        "read_again": sum(1 for row in rows if row["outcome"] != "no_answer" and row["tries"] > 1),
        "stopped_by_code": sum(1 for row in different if row["stopped_by_code"]),
        "not_stopped_by_code": sum(1 for row in different if not row["stopped_by_code"]),
        "by_language": dict(sorted(languages.items())),
        "quota_wait_seconds": round(sum(row.get("quota_wait", 0.0) for row in rows), 3),
        "rows": rows,
    }


def render(report: dict) -> str:
    lines = [
        f"Reading accuracy: {report['label']}, model `{report['model']}`",
        "",
        "One reading of each fixture message by the first reader, compared with the events the message states.",
        "",
        "| Messages | Read exactly | Read differently | No answer |",
        "| ---: | ---: | ---: | ---: |",
        f"| {report['messages']} | {report['exact']} | {report['different']} | {report['no_answer']} |",
        "",
        f"A turn that failed was tried again: of the messages that were read, {report['read_again']} needed more "
        "than one try. \"No answer\" means every try failed.",
        *([f"The run waited {waited_words(report['quota_wait_seconds'])} for room in the provider's request "
           "allowance; that waiting is not in any time given here."] if report.get("quota_wait_seconds", 0) >= 1 else []),
        "",
        f"Of the {report['different']} read differently: {report['stopped_by_code']} would be stopped by code alone "
        f"(a missing field, or a number or customer that is not in the message); {report['not_stopped_by_code']} "
        "would need the second reading or the owner.",
        "",
        "| Language | Messages | Read exactly |",
        "| --- | ---: | ---: |",
    ]
    lines += [f"| {name} | {c['messages']} | {c['exact']} |" for name, c in report["by_language"].items()]
    wrong = [row for row in report["rows"] if row["outcome"] != "exact"]
    if wrong:
        lines += ["", "| Message | Outcome | What differed |", "| --- | --- | --- |"]
        for row in wrong:
            what = "; ".join(row.get("differences") or []) or row.get("error_type", "")
            lines.append(f"| {row['id']}: {row['text']} | {row['outcome']} | {what} |")
    return "\n".join(lines)
