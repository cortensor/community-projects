"""fixwatch ask: one short question to an OpenMinion agent over the golden results, answer checked in plain code.

The agent has a single READ_ONLY tool (read_result, shared with summarize). Its one-line answer is kept only if
summarize.validate finds every version and PR in it in the results for that issue.
"""
from __future__ import annotations

import time

from openminion import Agent, ProviderError

from .extract import scrub
from .summarize import load_facts, make_tools, validate

INSTRUCTIONS = """You answer questions about Fixwatch results. Call read_result for the issue, then reply with
exactly one line in this form and nothing else:
- #<issue>: first wheel <version>; accepted fix #<pr>[, #<pr>]; BUG on <version or range>
Copy every number from the tool result. Never invent a fact."""


def answer_line(reply: str, issue: int) -> str:
    """The reply's line about the issue, put in the digest's '- #N:' form so validate can check it."""
    for line in reply.splitlines():
        for tag in (f"#{issue}:", f"#{issue} "):  # models sometimes prefix the line, e.g. "openminion: - #384: ..."
            i = line.find(tag)
            if i >= 0:
                return "- " + line[i:].strip()
    return ""


def ask(issue: int, agent_id: str | None = None, say=print) -> dict:
    facts = load_facts()
    if issue not in facts:
        raise SystemExit(f"#{issue} has no shipped golden result")
    calls: list[str] = []
    read_result, _, _ = make_tools(facts, [], calls)
    t0, reply, stats = time.time(), "", None
    say(f"agent: OpenMinion Agent, one READ_ONLY tool (read_result)   question: #{issue}")
    try:
        with Agent(instructions=INSTRUCTIONS, tools=[read_result], agent_id=agent_id,
                   session_id=f"fixwatch-ask-{issue}") as agent:
            result = agent.run(f"Which wheel first shows the fix for #{issue}, what is its accepted fix, and "
                               f"where does the BUG control show?", timeout_seconds=900)
            reply, stats = result.text, result.stats
    except ProviderError as e:
        reply = f"provider error: {e.code}"
    except Exception as e:  # report a crash inside the turn instead of hiding it
        reply = f"error: {type(e).__name__}: {e}"
    say(f"tool calls: {', '.join(calls) or 'none'}")
    say(f"model answer: {scrub(reply).strip()}")
    line = answer_line(reply, issue)
    reasons = validate(line, facts, [issue]) if line else ["no '#N:' line in the reply"]
    status = "ACCEPTED" if not reasons else "REJECTED"
    say(f"check against results/golden/{issue}.json: {status}" + (f" ({'; '.join(reasons)})" if reasons else ""))
    secs = round(time.time() - t0, 1)
    say(f"{(stats or {}).get('llm_calls', '?')} LLM calls, {secs} s")
    return {"issue": issue, "status": status, "reasons": reasons, "reply": scrub(reply), "tool_calls": calls,
            "seconds": secs}
