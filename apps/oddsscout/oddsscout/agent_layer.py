"""Model layer on the OpenMinion 0.1 Python SDK.

Design rule learned in the Day-1 spike: a small local model extracts fields
and explains, but it must never do the arithmetic (it hallucinated a win
rate and claimed a tool produced it). So extraction is schema-validated
(``output_type``), all math happens in :mod:`oddsscout.core`, and the write
action (marking a contest entered) is a ``dangerous=True`` tool routed
through OpenMinion's human approval callback.
"""

from __future__ import annotations

import json

from pydantic import BaseModel, Field

from .core import Contest, EnteredLedger, contest_to_dict

# The spike showed OpenMinion's freshness classifier (the model itself)
# misroutes contest text as a live-data sports/finance question unless the
# prompt states the task is self-contained.
SELF_CONTAINED = (
    "This is a self-contained text-processing task. Use only the text below; "
    "no live, current, or external data is needed or wanted. "
)


class ExtractedContest(BaseModel):
    name: str
    entry_fee_usd: float = Field(description="0 if free to enter")
    prize_pool_usd: float
    paid_places: int
    participants: int
    deadline_days: int | None = None

    def to_contest(self) -> Contest:
        return Contest(**self.model_dump())


def parse_extracted(text: str) -> ExtractedContest:
    """Tolerant parse: strip fences, unwrap a single nested object.

    The 1.5b model wrapped its JSON in {"contest": {...}}; the SDK's
    output_type coercion rejects that and discards the raw reply, so we
    parse ourselves and can retry with the error as feedback.
    """
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.strip("`")
        if stripped.startswith("json"):
            stripped = stripped[4:]
    data = json.loads(stripped[stripped.index("{"):stripped.rindex("}") + 1])
    if isinstance(data, dict) and len(data) == 1:
        inner = next(iter(data.values()))
        if isinstance(inner, dict) and "name" in inner:
            data = inner
    return ExtractedContest.model_validate(data)


def extract_contest(blurb: str, *, timeout_seconds: float = 900) -> Contest:
    """Use a real model (via OpenMinion) to extract contest fields."""
    from openminion import Agent

    prompt = (
        SELF_CONTAINED
        + "Extract the contest fields from this announcement and reply with "
        "one flat JSON object only (no wrapper key, no markdown), with keys: "
        "name, entry_fee_usd, prize_pool_usd, paid_places, participants, "
        "deadline_days.\n\nAnnouncement:\n" + blurb
    )
    last_error: Exception | None = None
    for attempt in range(2):
        with Agent(
            instructions="You extract structured contest data from announcements.",
        ) as agent:
            result = agent.run(prompt, timeout_seconds=timeout_seconds)
        try:
            return parse_extracted(result.text).to_contest()
        except Exception as exc:  # noqa: BLE001 - retry with feedback
            last_error = exc
            prompt += (
                f"\n\nYour previous reply failed validation: {exc}. "
                "Reply again with one flat JSON object only."
            )
    raise RuntimeError(f"extraction failed after retry: {last_error}")


def brief_is_faithful(text: str, ranked: list[Contest]) -> bool:
    """Guard: brief must name the true top pick with its true odds.

    Day-2 demo finding: the 1.5b model once wrote that the 4th-ranked
    contest (0.25%) had "the highest win probability ... ranked 1st".
    Pre-computed numbers are not enough; the prose needs checking too.
    """
    if not ranked:
        return False
    top = ranked[0]
    odds_forms = {f"{top.win_probability:.2%}", f"{top.win_probability:.4%}"}
    return top.name in text and any(o in text for o in odds_forms)


def explain_ranking(ranked: list[Contest], *, timeout_seconds: float = 900) -> str:
    """Ask the model to explain a ranking whose numbers are pre-computed.

    The brief is validated against the ranking (top pick + its odds);
    one retry with corrective feedback, then a deterministic fallback
    line rather than publishing a wrong brief.
    """
    from openminion import Agent

    lines = "\n".join(
        f"{i}. {c.name} — win odds {c.win_probability:.2%} "
        f"({c.paid_places}/{c.participants}), pool ${c.prize_pool_usd:g}, "
        f"EV ${c.expected_value_usd:.2f}"
        for i, c in enumerate(ranked, 1)
    )
    prompt = (
        SELF_CONTAINED
        + "These contests are ALREADY ranked, best first (rank 1 has the "
        "highest win odds). Write a short brief of 2-3 sentences. Your "
        f"first sentence must start with 'Top pick: {ranked[0].name}' and "
        f"state its win odds {ranked[0].win_probability:.2%}. "
        "Do not recompute, change, or re-rank any number.\n\n" + lines
    )
    for _ in range(2):
        with Agent(instructions="You write concise contest-entry briefs.") as agent:
            result = agent.run(prompt, timeout_seconds=timeout_seconds)
        if brief_is_faithful(result.text, ranked):
            return result.text
        prompt += (
            "\n\nYour previous brief was wrong: it did not name "
            f"{ranked[0].name} ({ranked[0].win_probability:.2%}) as the "
            "top pick. Rank 1 above is the highest win odds. Try again."
        )
    top = ranked[0]
    return (f"Top pick: {top.name} — win odds {top.win_probability:.2%} "
            f"({top.paid_places}/{top.participants}), pool "
            f"${top.prize_pool_usd:g}. (deterministic fallback: model "
            "brief failed validation twice)")


def mark_entered_with_approval(
    name: str, ledger: EnteredLedger, approve: bool
) -> str:
    """Write action behind OpenMinion's human approval gate.

    ``approve`` stands in for the human at the terminal; the callback is what
    OpenMinion invokes before running the dangerous tool.
    """
    from openminion import Agent, tool

    @tool(dangerous=True)
    def mark_entered(contest_name: str) -> str:
        """Record a contest as entered in the dedup ledger (write action)."""
        added = ledger.mark_entered(contest_name)
        return f"recorded: {contest_name}" if added else "already recorded"

    def approval_callback(tool_name, args, approval_id) -> bool:
        print(f"[approval] {tool_name}({args}) -> {'yes' if approve else 'no'}")
        return approve

    with Agent(
        instructions="Use the mark_entered tool exactly as requested.",
        tools=[mark_entered],
        forced_tools=["mark_entered"],
    ) as agent:
        result = agent.run(
            SELF_CONTAINED
            + f"Call mark_entered with contest_name={name!r}.",
            timeout_seconds=900,
            approval_callback=approval_callback,
        )
    return result.text
