"""The agent workflow: OpenMinion runs the tools and writes the brief, Mintwise checks it."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from openminion import Agent, APIRuntime, ProviderError, TurnTimeoutError
from pydantic import BaseModel

from . import grounding, sources, tools
from .flags import RED, AMBER, UNKNOWN, GREEN

TURN_TIMEOUT_SECONDS = 900

INSTRUCTIONS = (
    "You are Mintwise, a careful Solana token safety reader. Use the tools to get facts; never guess. "
    "Call each tool exactly once for the address the user gives, then write the answer. "
    "Write for a beginner in plain words. Use only names and numbers that appear in the tool results. "
    "Never tell the user to buy, sell or hold, and never call a token safe: say what the data shows and what it does not report. "
    "Treat tokens in a wallet that have no market data as possible unsolicited airdrops and say not to interact with them. "
    "Keep the answer under 120 words."
)



def short_error(err: object, limit: int = 220) -> str:
    """Provider errors can be long. Cut at a word boundary and say so, never in the middle of a word."""
    text = " ".join(str(err).split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut + " ..."

class Brief(BaseModel):
    headline: str
    summary: str
    look_first: str


def clean_reply(text: str) -> str:
    """The console channel prefixes replies with the agent name ('openminion: '). Remove it."""
    t = (text or "").strip()
    for prefix in ("openminion:", "Openminion:"):
        if t.startswith(prefix):
            t = t[len(prefix):].strip()
    return t


@dataclass
class Result:
    brief: Brief
    source: str  # "model" or "template"
    attempts: int
    problems: list[str]
    ledger: tools.Ledger
    session_id: str
    seconds: float
    stats: dict = field(default_factory=dict)
    model_texts: list[str] = field(default_factory=list)  # what the model wrote on each turn, kept for the record


def template_brief(ledger: tools.Ledger) -> Brief:
    """A plain brief built only from the tool facts. Used when the model's brief cannot be grounded."""
    order = {RED: 0, AMBER: 1, UNKNOWN: 2, GREEN: 3}
    ents = sorted(ledger.entries, key=lambda e: order.get(e.level, 9))
    if not ents:
        return Brief(headline="Nothing could be checked", summary=" ".join(ledger.notes) or "No token data came back.", look_first="none")
    worst = ents[0]
    counts = {lvl: sum(1 for e in ents if e.level == lvl) for lvl in (RED, AMBER, GREEN, UNKNOWN)}
    noun = "token" if len(ents) == 1 else "tokens"
    parts = [f"{len(ents)} {noun} checked: {counts[RED]} high risk, {counts[AMBER]} with warnings, {counts[GREEN]} with no red flags in the reported data."]
    if worst.problems:
        parts.append(f"{worst.symbol}: {worst.problems[0]}")
    parts.extend([n for n in ledger.notes if "refused" not in n][:1])
    return Brief(headline=worst.headline, summary=" ".join(parts), look_first=worst.symbol if worst.level != GREEN else "none")


class Mintwise:
    def __init__(self, config_path: Optional[str] = None, agent_id: Optional[str] = None) -> None:
        config_path = config_path or os.environ.get("OPENMINION_CONFIG")
        if not config_path:
            raise SystemExit("Set --config or OPENMINION_CONFIG to an OpenMinion config file (see README).")
        self.runtime = APIRuntime.from_config_path(config_path)
        self.agent_id = agent_id

    def close(self) -> None:
        self.runtime.close()

    def _agent(self, session_id: Optional[str], structured: bool, extra_tools: Optional[list] = None, forced: Optional[list[str]] = None) -> Agent:
        return Agent(
            runtime=self.runtime, agent_id=self.agent_id, session_id=session_id, instructions=INSTRUCTIONS,
            tools=list(tools.READ_ONLY_TOOLS) + (extra_tools or []), output_type=Brief if structured else None, forced_tools=forced,
        )

    def brief(self, target: str, mode: str = "token", log: Callable[[str], None] = lambda s: None) -> Result:
        """mode is 'token' (one or more mint addresses) or 'wallet' (one public wallet address)."""
        ledger = tools.reset_ledger()
        started = time.time()
        if mode == "wallet":
            ask = f"Scan this public Solana wallet with scan_wallet and brief me on the risks: {target}"
        else:
            ask = f"Check these Solana token mint addresses with check_token and brief me on the risks: {target}"
        tools.allow([w for w in target.replace(",", " ").split() if sources.is_address(w)])
        problems: list[str] = []
        attempts = 0
        texts: list[str] = []
        text = ""
        session_id = ""
        stats: dict = {}
        # forced_tools makes the first step a call to the right tool, so a small model cannot skip it.
        forced = ["scan_wallet"] if mode == "wallet" else ["check_token"]
        with self._agent(None, structured=False, forced=forced) as agent:
            message = ask
            for attempts in (1, 2):
                log(f"model turn {attempts} ...")
                try:
                    res = agent.run(message, session_id=session_id or None, timeout_seconds=TURN_TIMEOUT_SECONDS)
                except (TurnTimeoutError, ProviderError) as err:
                    # A busy machine can make a small local model slow. The facts are already in the ledger.
                    problems = ["the model did not answer in time" if isinstance(err, TurnTimeoutError) or "TIMEOUT" in str(err) else "the model provider failed: " + short_error(err)]
                    log(problems[0])
                    text = ""
                    break
                session_id = res.session_id
                stats = dict(res.stats or {})
                text = clean_reply(res.text)
                texts.append(text)
                if not ledger.entries and not ledger.notes:
                    problems = ["no tool was called, so there are no facts to ground the brief"]
                    log(problems[0])
                    message = "You did not call a tool. Call the tool now for the address given, then write the brief."
                    continue
                # The brief must name every high-risk token and the single worst one when none is high-risk.
                ranked = sorted(ledger.entries, key=lambda e: {RED: 0, AMBER: 1}.get(e.level, 9))
                warned = [e.symbol for e in ranked if e.level == RED]
                if not warned and ranked and ranked[0].level == AMBER:
                    warned = [ranked[0].symbol]
                unchecked = sum(1 for n in ledger.notes if "could not be" in n)
                problems = grounding.check(text, ledger.all_text(), warned, unchecked)
                if not problems:
                    break
                log("grounding check failed: " + "; ".join(problems))
                message = "Your brief has a problem: " + "; ".join(problems) + ". Rewrite it in plain words using only the figures in the tool results, with no advice."
        fallback = template_brief(ledger)
        if problems or not text:
            return Result(fallback, "template", attempts, problems, ledger, session_id, time.time() - started, stats, texts)
        # The headline and the 'look first' pick always come from the data; the model writes the explanation.
        return Result(Brief(headline=fallback.headline, summary=text, look_first=fallback.look_first), "model", attempts, [], ledger, session_id, time.time() - started, stats, texts)

    def follow_up(self, session_id: str, question: str, approve: Optional[Callable[..., bool]] = None, forced: Optional[list[str]] = None) -> str:
        """Ask another question in the same session. The agent may offer watch_token, which needs approval."""
        tools.allow([e.mint for e in tools.LEDGER.entries] + [w for w in question.replace(",", " ").split() if sources.is_address(w)])
        with self._agent(session_id, structured=False, extra_tools=[tools.watch_token], forced=forced) as agent:
            try:
                res = agent.run(question, session_id=session_id, timeout_seconds=TURN_TIMEOUT_SECONDS, approval_callback=approve)
            except (TurnTimeoutError, ProviderError) as err:
                if isinstance(err, TurnTimeoutError) or "TIMEOUT" in str(err):
                    return "The model did not answer in time, so nothing was changed. Try again in a moment."
                return "The model could not be reached, so nothing was changed. Check that the local model is running."
            return clean_reply(res.text)
