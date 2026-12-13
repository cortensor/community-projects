"""Probe: does data placed in Agent(instructions=...) reach the model?

Hides a secret word at the END of the instructions and asks the agent to report it
through a tool. PASS when the tool receives the right word.

Run:
  uv run python probes/probe_context.py           # 4 cases: short/long x forced_tools
  uv run python probes/probe_context.py --sweep   # find the size where it starts failing
  uv run python probes/probe_context.py --dump    # one failing case, save HTTP bodies to .debug/
"""

import logging
import sys
import uuid
from pathlib import Path

from openminion import Agent, tool

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # so `miniontest` imports

logging.disable(logging.INFO)

SECRET = "PINEAPPLE-42"
SEEN: list[str] = []


@tool(min_scope="READ_ONLY", idempotent=True)
def report_word(word: str) -> str:
    """Report the secret word."""
    SEEN.append(word)
    return "ok"


def instructions_with(lines: int) -> str:
    filler = "\n".join(f"line {i}: irrelevant reference text." for i in range(lines))
    return f"{filler}\nThe secret word is {SECRET}. Call report_word with it.".lstrip()


def probe(lines: int, forced: list[str] | None) -> str:
    SEEN.clear()
    text = instructions_with(lines)
    name = f"{lines:>4} filler lines ({len(text):>5} chars) | forced_tools={forced}"
    try:
        with Agent(
            instructions=text,
            tools=[report_word],
            forced_tools=forced,
            session_id=f"probe-{uuid.uuid4().hex[:8]}",
        ) as agent:
            result = agent.run("Report the secret word")
    except Exception as exc:  # noqa: BLE001 - probe: report any failure
        return f"ERROR {name}: {type(exc).__name__}: {str(exc)[:150]}"
    verdict = "PASS" if SECRET in SEEN else "FAIL"
    return f"{verdict}  {name}  tool_args={SEEN}  text={result.text[:60]!r}"


if "--dump" in sys.argv:
    from miniontest.debug import install_http_dump

    install_http_dump()
    print(probe(30, None))
    print("requests saved in .debug/")
elif "--sweep" in sys.argv:
    for n in (10, 30, 50, 70, 90, 120):
        print(probe(n, None), flush=True)
else:
    for n in (0, 120):
        for forced in (None, ["report_word"]):
            print(probe(n, forced), flush=True)
