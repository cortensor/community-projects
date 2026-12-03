"""MinionMesh — a three-agent research desk built on the OpenMinion SDK.

Pipeline (each stage is a separate OpenMinion ``Agent`` built from a named
profile in ``openminion/.openminion/agents.json``):

1. **Researcher** (profile ``researcher``) — reads a small bundled corpus
   through two custom tools (``list_sources`` / ``read_source``) and extracts
   cited claims.
2. **Critic** (profile ``critic``) — re-reads the corpus, checks every claim,
   and grades five "popular claims" from an unverified clippings file.
3. **Coordinator** (profile ``coordinator``) — merges claims + verdicts into
   a short Markdown brief, written to ``output/brief.md``. A follow-up
   question on the same Coordinator session then tests session memory.

Design note (learned the hard way, see README "What We Learned"): the agents
are constructed as plain ``Agent`` objects with imperative, tool-first user
prompts. In our testing on a small local model, agents created through the
``subagent()`` delegation helper answered from parametric memory and never
emitted a tool call, while a plain agent with an explicit "use your tools
now" prompt did call the tools (verified in
``examples/grounded_tool_test.py``). The ``subagent()`` variant was run and
recorded separately (``examples/run1_fallback_transcript.txt`` and
``examples/run2_native_subagent_partial.txt``). Note that at 1.5B size the
full pipeline below is slow — tens of minutes per stage on CPU — and the
recorded evidence in ``examples/run_transcript.txt`` documents exactly
which runs completed and which did not.

Run it with::

    python -m minionmesh.desk "How did the modern bicycle emerge?"

Requires a running model provider configured in
``openminion/.openminion/agents.json`` (we use a local Ollama server).
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

from openminion import Agent

from .tools import list_sources, read_source

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = PROJECT_ROOT / "openminion" / ".openminion" / "agents.json"
OUTPUT_DIR = PROJECT_ROOT / "output"

DEFAULT_QUESTION = (
    "How did the modern bicycle emerge, why is it stable and efficient, "
    "and which popular claims about bicycles should be treated with caution?"
)

RESEARCHER_INSTRUCTIONS = (
    "You are the Researcher in a small research desk. You answer ONLY from "
    "documents you read with your tools in this conversation. Never use your "
    "own knowledge. Keep your final answer short."
)

RESEARCHER_PROMPT = (
    "Use your tools now, in this order: first call list_sources; then call "
    "read_source for 01_origins.md; then call read_source for 02_physics.md; "
    "then call read_source for 03_city_use.md. After the tool results, reply "
    "with exactly 6 numbered claims copied from facts in those documents, "
    "one claim per line, each ending with the source file in brackets like "
    "[01_origins.md]. Then add a 2-sentence paragraph headed 'SUMMARY:'. "
    "Research question: {question}"
)

CRITIC_INSTRUCTIONS = (
    "You are the Critic in a small research desk. You check claims against "
    "fixed historical reference documents. This task is only about the "
    "past; it does not depend on current events, live data, or today's "
    "date. Keep every verdict line short."
)

CRITIC_PROMPT = (
    "Use your tools now: call read_source for 04_common_claims.md, and "
    "re-read any of 01_origins.md, 02_physics.md, 03_city_use.md you need. "
    "Then judge the claims below. For each, output one short line: "
    "'CLAIM <n>: SUPPORTED|UNSUPPORTED|CONTRADICTED - <reason naming the "
    "source file>'. A claim is SUPPORTED only if a source in 01-03 states "
    "it. Also judge the five popular claims A-E from 04_common_claims.md "
    "and output 'POPULAR A:' to 'POPULAR E:' lines in the same format.\n\n"
    "Claims to check:\n{claims}"
)

COORDINATOR_INSTRUCTIONS = (
    "You are the Coordinator of a small research desk. You merge a "
    "Researcher's claims and a Critic's verdicts into a short Markdown "
    "brief. Keep only SUPPORTED claims as findings. Put every popular "
    "claim marked UNSUPPORTED or CONTRADICTED in a 'Treat with caution' "
    "section. Keep the brief under 250 words."
)


def _banner(title: str) -> None:
    print(f"\n===== {title} =====", flush=True)


def run_desk(question: str = DEFAULT_QUESTION) -> Path:
    started = time.time()
    _banner("QUESTION")
    print(question)

    researcher = Agent(
        instructions=RESEARCHER_INSTRUCTIONS,
        config_path=str(CONFIG_PATH),
        agent_id="researcher",
        tools=[list_sources, read_source],
        name="researcher",
    )
    t0 = time.time()
    research = researcher.run(RESEARCHER_PROMPT.format(question=question))
    _banner(f"RESEARCHER (session={research.session_id}, {time.time() - t0:.0f}s)")
    print(research.text)

    critic = Agent(
        instructions=CRITIC_INSTRUCTIONS,
        config_path=str(CONFIG_PATH),
        agent_id="critic",
        tools=[read_source],
        name="critic",
    )
    t0 = time.time()
    verdicts = critic.run(CRITIC_PROMPT.format(claims=research.text))
    _banner(f"CRITIC (session={verdicts.session_id}, {time.time() - t0:.0f}s)")
    print(verdicts.text)

    coordinator = Agent(
        instructions=COORDINATOR_INSTRUCTIONS,
        config_path=str(CONFIG_PATH),
        agent_id="coordinator",
        name="coordinator",
        session_id="minionmesh-coordinator",
    )
    t0 = time.time()
    brief = coordinator.run(
        "Research question:\n"
        f"{question}\n\n"
        "Researcher output:\n"
        f"{research.text}\n\n"
        "Critic verdicts:\n"
        f"{verdicts.text}\n\n"
        "Write the final brief now."
    )
    _banner(f"COORDINATOR BRIEF (session={brief.session_id}, {time.time() - t0:.0f}s)")
    print(brief.text)

    OUTPUT_DIR.mkdir(exist_ok=True)
    brief_path = OUTPUT_DIR / "brief.md"
    brief_path.write_text(brief.text + "\n", encoding="utf-8")
    print(f"\n[brief written to {brief_path}]")

    t0 = time.time()
    follow_up = coordinator.run(
        "From the brief you just wrote: which popular-claim letters (A-E) "
        "are in the 'Treat with caution' section? Reply with the letters "
        "only, like 'A, C'."
    )
    _banner(f"COORDINATOR FOLLOW-UP, SAME SESSION ({time.time() - t0:.0f}s)")
    print(follow_up.text)

    _banner(f"DONE in {time.time() - started:.0f}s")
    return brief_path


def main() -> None:
    question = " ".join(sys.argv[1:]).strip() or DEFAULT_QUESTION
    run_desk(question)


if __name__ == "__main__":
    main()
