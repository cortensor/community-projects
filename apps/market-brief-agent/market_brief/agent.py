"""Market Brief Agent: one small OpenMinion agent that briefs you on the
crypto market using live public data, not model memory.

Run it through run.py (which wires the free OpenRouter model credential
in at runtime) or directly once OPENROUTER_API_KEY is set in the
environment:

    python -m market_brief.agent "How is BTC doing today?"
    python -m market_brief.agent --session demo-1 "And SOL?"

The model answers only from the numbers its tools return. If a tool has
no data, the agent says so instead of guessing.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from openminion import Agent, ProviderError, tool  # noqa: F401  (tool re-exported for clarity)

from market_brief.tools import get_coin_price, get_market_overview, get_top_movers

PROJECT_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = str(PROJECT_DIR / ".openminion" / "agents.json")

DEFAULT_MODEL = "meta/muse-ember-1.1:free"
FALLBACK_MODELS = [
    "stealth/tinsel-alpha",
]

INSTRUCTIONS = """You are the Market Brief Agent. You brief the user on the
crypto market using live public data from your tools.

Rules:
1. For any price, 24h change, top mover, or market-wide question, call
   the matching tool first. Never state a price or a percentage from
   memory.
2. Quote the exact numbers the tool returned, with USD prices and 24h
   change where available. Always mention the retrieved_at timestamp from
   the tool result, so the reader knows when the numbers were fetched.
   Mention that the numbers are live from CoinGecko.
3. Keep the brief short: one or two sentences per coin, then a one-line
   takeaway. No hype, no investment advice.
4. If a tool returns an error or no data for a coin, say so plainly
   instead of guessing.
5. In a follow-up question, use the earlier turns in this session for
   context instead of re-asking the user.
"""


def build_agent(
    *, model: str, session_id: str | None = None, instructions: str = INSTRUCTIONS
) -> Agent:
    """Build the agent with its three read-only market tools."""
    return Agent(
        instructions=instructions,
        model=model,
        tools=[get_coin_price, get_top_movers, get_market_overview],
        session_id=session_id,
        config_path=CONFIG_PATH,
    )


def run_brief(
    question: str, *, model: str = DEFAULT_MODEL, session_id: str | None = None
):
    """Run one turn and return the agent result."""
    started = time.monotonic()
    with build_agent(model=model, session_id=session_id) as agent:
        result = agent.run(question)
    elapsed = time.monotonic() - started
    print(
        f"[run] model={model} session={result.session_id} "
        f"elapsed={elapsed:.1f}s",
        file=sys.stderr,
    )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="market-brief-agent",
        description="Ask the Market Brief Agent about the crypto market.",
    )
    parser.add_argument("question", nargs="+", help="Your market question.")
    parser.add_argument(
        "--session",
        default=None,
        help="Session id to keep follow-ups in one conversation.",
    )
    parser.add_argument(
        "--model",
        default=DEFAULT_MODEL,
        help=f"OpenRouter model id (default: {DEFAULT_MODEL}).",
    )
    args = parser.parse_args(argv)
    question = " ".join(args.question).strip()
    if not question:
        print("market-brief-agent: empty question", file=sys.stderr)
        return 2
    try:
        result = run_brief(
            question, model=args.model, session_id=args.session
        )
    except ProviderError as exc:
        print(f"market-brief-agent: provider failed: {exc}", file=sys.stderr)
        return 1
    print(result.text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
