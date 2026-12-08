"""Which second turn in a session gets the canned "task conditions" reply?

Runs four small scenarios and prints, for each turn, whether the text is the
runtime's clarify message instead of a model answer.

  A  structured output, fresh session, one turn
  B  two plain turns in one session (as examples/sdk/sessions.py)
  C  plain turn, then a structured turn, same session
  D  forced-tool turn, then a plain turn, same session
"""

from __future__ import annotations

import logging
import sys
import uuid

from pydantic import BaseModel

from openminion import Agent, AgentOutputValidationError, tool

CANNED = "could not safely update the task conditions"


class Color(BaseModel):
    color: str


@tool(min_scope="READ_ONLY", idempotent=True)
def lookup_order(order_id: str) -> str:
    """Return the current status for one order."""

    return f"order {order_id}: ready"


def show(label: str, fn) -> None:
    try:
        result = fn()
        text = result.text if result.text is not None else repr(result.output)
    except AgentOutputValidationError as exc:
        text = f"[AgentOutputValidationError] {exc.raw_text}"
    except Exception as exc:  # noqa: BLE001 - this script reports whatever happens
        text = f"[{type(exc).__name__}] {exc}"
    flag = "CANNED" if CANNED in text else "ok"
    print(f"{label:28} {flag:7} {text[:150]!r}", flush=True)


def main() -> int:
    logging.disable(logging.INFO)
    which = set(sys.argv[1:]) or set("ABCD")
    sid = lambda: "repro-" + uuid.uuid4().hex[:10]  # noqa: E731

    if "A" in which:
        with Agent(instructions="Return JSON with one string field named color.", output_type=Color, session_id=sid()) as agent:
            show("A structured, fresh", lambda: agent.run("The launch color is teal. Return it."))

    if "B" in which:
        with Agent(session_id=sid()) as agent:
            show("B plain 1", lambda: agent.run("Remember that the launch color is teal."))
            show("B plain 2, same session", lambda: agent.run("What is the launch color?"))

    if "C" in which:
        session = sid()
        with Agent(session_id=session) as agent:
            show("C plain 1", lambda: agent.run("Remember that the launch color is teal."))
        with Agent(instructions="Return JSON with one string field named color.", output_type=Color, session_id=session) as agent:
            show("C structured 2, same session", lambda: agent.run("What is the launch color? Return JSON."))

    if "D" in which:
        session = sid()
        with Agent(instructions="Use lookup_order and answer in one sentence.", tools=[lookup_order], forced_tools=["lookup_order"], session_id=session) as agent:
            show("D forced tool 1", lambda: agent.run("Check order A-104"))
        with Agent(session_id=session) as agent:
            show("D plain 2, same session", lambda: agent.run("Which order did I just ask about?"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
