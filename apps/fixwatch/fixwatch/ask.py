"""fixwatch ask: one short question to an OpenMinion agent over the golden results, answer checked in plain code.

The agent has a single READ_ONLY tool (read_result, shared with summarize). Its one-line answer is kept only if
summarize.validate finds every version and PR in it in the results for that issue.
"""
from __future__ import annotations

import time

from openminion import Agent, ProviderError

from .extract import TASK_REFUSED, scrub
from .lease import hold_turns_longer
from .summarize import load_facts, make_tools, validate

INSTRUCTIONS = """You answer questions about Fixwatch results. Call read_result for the issue, then reply with
one line in this form, then the status line the SDK asks for, and nothing else:
- #<issue>: first wheel <version>; accepted fix #<pr>[, #<pr>]; BUG on <version or range>
<finalization_status>{"status":"final_answer","reasoning":"answered from read_result"}</finalization_status>
Copy every number from the tool result. Never invent a fact. If you are asked for a `final_answer`, copy the line that
starts with "- #" into it unchanged.
If a tool has a `task_update` argument, `objective` is required in it. On your first call send exactly:
{"operation": "start", "expected_revision": 0, "objective": "Answer the question", "user_quote": "Which wheel first shows the fix"}"""
QUESTION = ("Which wheel first shows the fix for #{0}, what is its accepted fix, and "
            "where does the BUG control show?")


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
    t0, reply, llm_calls = time.time(), "", 0
    hold_turns_longer()
    say(f"agent: OpenMinion Agent, one READ_ONLY tool (read_result)   question: #{issue}")
    try:
        with Agent(instructions=INSTRUCTIONS, tools=[read_result], agent_id=agent_id,
                   session_id=f"fixwatch-ask-{issue}-{time.time_ns()}") as agent:
            for left in (3, 2, 1, 0):
                try:
                    result = agent.run(QUESTION.format(issue), timeout_seconds=1800)
                except ProviderError as e:  # the SDK never retries the Cortensor Portal; the only tool here is read-only
                    if not left or e.code == "AUTH_ERROR":
                        raise
                    say(f"provider error {e.code}, sending the question again in 20 s")
                    time.sleep(20)
                    continue
                reply, llm_calls = result.text, llm_calls + ((result.stats or {}).get("llm_calls") or 0)
                if not left or calls or TASK_REFUSED not in result.text:
                    break
                say("the SDK turned the first tool call down before it ran, sending the question again")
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
    say(f"{llm_calls or '?'} LLM calls, {secs} s")
    return {"issue": issue, "status": status, "reasons": reasons, "reply": scrub(reply), "tool_calls": calls,
            "seconds": secs}
