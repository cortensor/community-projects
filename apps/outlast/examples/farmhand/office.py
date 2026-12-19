"""The office service: staff reports become ledger rows, as a durable Outlast job.

    read         model   an OpenMinion agent turns the message into events (typed output)
    check        code    a message with no farm event is refused; every number and customer
                         the message does not contain is listed
    second_read  model   an independent second reading by another agent; skipped after 8 tries
    compare      code    the two readings, field by field
    anomaly      code    farm rules: many deaths, an unusual price, an unknown customer
    approve      wait    anything listed above goes to the owner; the job waits, across
                         restarts, for as long as that takes
    commit       effect  the rows are written exactly once

A number reaches the ledger without the owner only when code found it in the message and,
where there are two readings, both agree on what it means. No model step can write.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from openminion import Agent

from examples.farmhand import ledger
from examples.farmhand.reading import (
    Event,
    ReportDraft,
    describe,
    differences,
    problems,
    read_draft,
    tidy,
    ungrounded,
)
from outlast.clock import Clock
from outlast.errors import OutputInvalid, Reject
from outlast.workflow import Registry, step, workflow

METHOD = "ledger.ingest"
STEPS = ("read", "check", "second_read", "compare", "anomaly", "approve", "commit")
SECOND_READ_ATTEMPTS = 8

_SHAPE = (
    'Reply with JSON only, in this shape: {"events": [{"kind": "mortality", "pen": 5, "count": 4}]}. '
    "Kinds and their fields: mortality (pen, count: birds that died); feed (bags: bags of feed used; "
    "pen if stated); collection (crates: crates of eggs collected; pen if stated); sale (crates, "
    "unit_price: naira for one crate, customer if named, paid: false when on credit or not yet paid, "
    "otherwise true); payment (customer, amount: naira paid). Use only numbers written in the "
    "report: write 4.9k as 4900 and 50k as 50000. Leave out a field the report does not state. "
    'If the report states no farm event, reply {"events": []}.'
)
# The kinds and their fields again, as the last thing the model reads. The first live reading
# (oss-20b on the Portal) had every number right under kinds and field names of its own:
# the instructions list ours, but OpenMinion puts them inside about 17,000 characters of its
# own system text, and the message named none. Read again with the list below, it used our
# names and gave the feed the pen of the deaths, so the list also says which fields are
# given only when the report states them.
_EVENTS = (
    "Each event is one of these. Leave out a field the report does not state:\n"
    '{"kind": "mortality", "pen": <pen number>, "count": <birds that died>}\n'
    '{"kind": "feed", "bags": <bags of feed used>, "pen": <pen number, only if the report says which pen the feed was for>}\n'
    '{"kind": "collection", "crates": <crates of eggs collected>, "pen": <pen number, only if the report says which pen>}\n'
    '{"kind": "sale", "crates": <crates sold>, "unit_price": <naira for one crate>, '
    '"customer": "<name, only if the report names the buyer>", '
    '"paid": <false when on credit or not yet paid, otherwise true>}\n'
    '{"kind": "payment", "customer": "<name>", "amount": <naira paid>}\n'
)
_REPLY_WITH = _EVENTS + 'Answer with one JSON object only, the events this report states: {"events": [{"kind": ..., ...}]}'
READER = (
    "You read daily reports sent by the staff of a poultry farm in Nigeria. They are written in "
    "English or Nigerian Pidgin. Turn the report into the events it states. " + _SHAPE
)
SECOND_READER = (
    "You are the second, independent reader of a poultry farm's staff reports, written in English "
    "or Nigerian Pidgin. You have not seen anyone else's reading. Go through the report number by "
    "number, decide what each one counts (a pen, birds, bags, crates, a price, money paid), and "
    "only then give the events. " + _SHAPE
)
_INSTRUCTIONS = {"read": READER, "second_read": SECOND_READER}
_TASK = {"read": "read", "second_read": "second reading"}


def message_for(step_name: str, text: str) -> str:
    """What the agent is sent for one turn. The task line lets a stand-in model tell the
    two readings apart; a real model reads the report below it. The last line says what
    to answer with: it is the last thing the model reads."""
    return f"Task: {_TASK[step_name]}.\nReport:\n{text}\nEnd of report.\n{_REPLY_WITH}"


def agent_for(step_name: str, *, session_id: str, fallback: bool = False) -> Callable[..., Agent]:
    """A factory for the agent of one reading. `fallback=True` gives it no output type:
    its reply comes back as text and `read_draft` reads it.

    Inside a job, Outlast builds the OpenMinion runtime and passes it in as `runtime`;
    called with nothing, the agent builds its own at its first run."""

    def make(runtime: Any = None) -> Agent:
        return Agent(
            instructions=_INSTRUCTIONS[step_name],
            output_type=None if fallback else ReportDraft,
            session_id=session_id,
            runtime=runtime,
        )

    return make


def _session(job_key: str, step_name: str, attempt: int) -> str:
    """A new session for every try, so a failed turn leaves nothing behind for the next."""
    safe = "".join(c if c.isalnum() else "-" for c in job_key)[:40]
    return f"{safe}-{step_name}-{attempt}-{uuid.uuid4().hex[:8]}"


def _input(ctx: Any) -> tuple[str, str]:
    text, day = ctx.input.get("text"), ctx.input.get("day")
    if not isinstance(text, str) or not text.strip():
        raise Reject("the input needs the text of the report")
    if not isinstance(day, str) or len(day) != 10:
        raise Reject("the input needs the day of the report as YYYY-MM-DD")
    return text, day


def _reading(ctx: Any, timeout: float) -> dict:
    """One reading of the report, as a step of the job."""
    text, _ = _input(ctx)
    name = ctx.step
    turn = ctx.agent_turn(
        agent_for(name, session_id=_session(ctx.job_key, name, ctx.attempt)),
        message_for(name, text),
        # A reply the typed agent refuses is read by `read_draft` at once. From the third
        # reading that cannot be used, an untyped agent is asked instead.
        fallback_factory=agent_for(name, session_id=_session(ctx.job_key, name, ctx.attempt), fallback=True),
        parse_fallback=read_draft,
        timeout_seconds=timeout,
    )
    output = turn.output
    if not isinstance(output, ReportDraft):
        try:
            output = read_draft(turn.text) if output is None else ReportDraft.model_validate(output)
        except ValueError as exc:
            raise OutputInvalid(f"the reply is not a reading: {exc}") from exc
    draft = tidy(output)
    wrong = problems(draft)
    if wrong and name == "read" and ctx.validation_failures >= 2:
        # The third reading, and a detail is still missing.
        # The report does not say it: asking again would spend the whole budget and leave
        # the job dead. End it with the reason, so the staff member can send the detail.
        raise Reject("the reading is incomplete after three tries: " + "; ".join(wrong))
    if wrong:
        raise OutputInvalid("; ".join(wrong))
    return draft.model_dump(exclude_none=True)


def _draft(output: dict) -> ReportDraft:
    return ReportDraft(events=[Event(**event) for event in output.get("events", [])])


def digest_of(events: list, reasons: list[str]) -> str:
    """What exactly the owner is asked to approve: this reading, for these reasons."""
    canonical = json.dumps({"events": events, "reasons": reasons}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def register(
    registry: Registry,
    *,
    db_path: str | Path,
    timeout: float,
    clock: Clock | None = None,
    read_budget: int | None = None,
    second_budget: int = SECOND_READ_ATTEMPTS,
    single_read: str = "commit",
) -> None:
    """Register the workflow METHOD.

    `db_path` is the job store's SQLite file, where `ledger.set_up` has put the farm's
    tables. `timeout` is the longest one model turn may take, in seconds. `read_budget` is
    how often the first reading may be tried before the job rests as dead (Outlast's
    default for a model step when None). `single_read` says what happens to a report whose
    second reading could not be had: "commit" records it marked `single_read`,
    "ask_owner" sends it to the owner.
    """
    if single_read not in ("commit", "ask_owner"):
        raise ValueError("single_read must be 'commit' or 'ask_owner'")
    clock = clock or Clock()

    @workflow(METHOD, registry=registry)
    class LedgerIngest:
        @step(kind="model", max_attempts=read_budget)
        def read(ctx):
            return _reading(ctx, timeout)

        @step
        def check(ctx):
            text, _ = _input(ctx)
            draft = _draft(ctx.outputs["read"])
            if not draft.events:
                raise Reject("no farm event in the message")
            return {"ungrounded": ungrounded(draft, text)}

        @step(kind="model", max_attempts=second_budget, on_exhausted="skip")
        def second_read(ctx):
            return _reading(ctx, timeout)

        @step
        def compare(ctx):
            second = ctx.outputs["second_read"]
            if second.get("skipped"):
                return {"outcome": "single_read", "differences": []}
            found = differences(_draft(ctx.outputs["read"]), _draft(second))
            return {"outcome": "differ" if found else "agree", "differences": found}

        @step
        def anomaly(ctx):
            _, day = _input(ctx)
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=30.0)
            try:
                return {"flags": ledger.anomalies(_draft(ctx.outputs["read"]), conn, day)}
            finally:
                conn.close()

        @step
        def approve(ctx):
            text, _ = _input(ctx)
            outputs = ctx.outputs
            reasons = [
                *outputs["check"]["ungrounded"],
                *outputs["compare"]["differences"],
                *outputs["anomaly"]["flags"],
            ]
            if single_read == "ask_owner" and outputs["compare"]["outcome"] == "single_read":
                reasons.append("only one reading of this report could be had")
            if not reasons:
                return {"asked": False, "reasons": []}
            events = outputs["read"]["events"]
            prompt = {
                "message": text,
                "reading": [describe(event) for event in _draft(outputs["read"]).events],
                "reasons": reasons,
            }
            ctx.wait_for_approval(digest_of(events, reasons), prompt)
            return {"asked": True, "reasons": reasons}

        @step
        def commit(ctx):
            _, day = _input(ctx)
            outputs = ctx.outputs
            draft = _draft(outputs["read"])
            asked = outputs["approve"]["asked"]
            reading = "owner_approved" if asked else outputs["compare"]["outcome"]
            rows = ledger.rows_for(
                ctx.job_key, draft, day=day, reading=reading,
                reporter=ctx.input.get("reporter"), at=clock.now(),
            )
            ctx.effect(f"ledger:{ctx.job_key}", lambda conn: ledger.write(conn, rows))
            return {
                "recorded": len(rows),
                "lines": [describe(event) for event in draft.events],
                "reading": reading,
            }
