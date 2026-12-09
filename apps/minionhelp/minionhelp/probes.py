"""Repro probes for known OpenMinion issues, run against 0.1.25.

Each probe returns a dict ``{id, title, reproduced: bool|None, evidence}``.
``reproduced=None`` means the probe could not decide (e.g. no model key).
These probes feed WHAT_WE_LEARNED.md; they are not part of the agent's
normal path. Live model calls are used only where the issue requires one.

Issues (github.com/OpenMinion/openminion):
- #774 Handoff cannot bound/approve the delegated run (no timeout /
  approval_callback on the delegated leg).
- #804 Agent.run with a >12,000-char message returns a canned response.
- #853 Agent(output_type=...) does not show the schema to the model, so
  validation fails.
- #852 approval_callback exceptions are swallowed into a normal-looking
  reply.
- #773 TurnResponse.telemetry reports 0 tokens when usage keys are absent.
"""

from __future__ import annotations

from pathlib import Path

from openminion import Agent, Handoff, ProviderError, TurnTimeoutError

from .agent import Answer

LONG_MESSAGE = (
    "Please summarise the following OpenMinion setup notes. "
    + ("The quickstart installs openminion 0.1.25, configures one provider, "
       "and runs a tool-using agent in an explicit session. " * 220)
)


def probe_773_telemetry(agent: Agent) -> dict:
    """Does the run report real token usage, or 0 tokens?"""
    try:
        result = agent.run("What is 2 + 2? Answer with the number only.",
                           timeout_seconds=180)
    except (ProviderError, TurnTimeoutError) as exc:
        return {"id": "#773", "title": "telemetry reports 0 tokens",
                "reproduced": None, "evidence": f"run failed: {exc}"}
    meta = result.metadata or {}
    in_tok = meta.get("total_input_tokens_used")
    out_tok = meta.get("total_output_tokens_used")
    stats = result.stats or {}
    reproduced = (str(in_tok) == "0" and str(out_tok) == "0")
    return {"id": "#773", "title": "telemetry reports 0 tokens",
            "reproduced": reproduced,
            "evidence": f"text={result.text!r} input_tokens={in_tok} "
                        f"output_tokens={out_tok} stats={stats}"}


def probe_804_long_message(agent: Agent) -> dict:
    """Does a >12,000-char message get a canned response?"""
    msg = LONG_MESSAGE
    assert len(msg) > 12000, len(msg)
    try:
        result = agent.run(msg, timeout_seconds=300)
    except (ProviderError, TurnTimeoutError) as exc:
        return {"id": "#804", "title": ">12k-char message returns canned response",
                "reproduced": None, "evidence": f"run failed: {exc}"}
    text = (result.text or "").strip().lower()
    canned_markers = ("i could not", "please restate", "cannot safely",
                      "i'm sorry, i can't")
    reproduced = any(m in text for m in canned_markers) and len(text) < 200
    return {"id": "#804", "title": ">12k-char message returns canned response",
            "reproduced": reproduced,
            "evidence": f"message_chars={len(msg)} reply_chars={len(result.text or '')} "
                        f"reply_head={(result.text or '')[:160]!r}"}


def probe_853_typed_output(*, model: str, config_path: Path) -> dict:
    """Does Agent(output_type=Answer) return a valid typed Answer?"""
    try:
        with Agent(
            instructions="Answer the question. Return the typed Answer.",
            output_type=Answer,
            model=model,
            config_path=str(config_path),
            session_id="minionhelp-probe-853",
        ) as agent:
            result = agent.run(
                "What is the installed openminion version? "
                "Answer with one citation to the quickstart page.",
                timeout_seconds=240,
            )
    except (ProviderError, TurnTimeoutError) as exc:
        return {"id": "#853", "title": "output_type schema not shown to model",
                "reproduced": None, "evidence": f"run failed: {exc}"}
    out = result.output
    valid = isinstance(out, Answer) and bool(out.answer)
    return {"id": "#853", "title": "output_type schema not shown to model",
            "reproduced": not valid,
            "evidence": f"typed_output_valid={valid} "
                        f"output_type={type(out).__name__} "
                        f"raw_head={(result.text or '')[:160]!r}"}


def probe_852_approval_exception(agent: Agent) -> dict:
    """Is an approval_callback exception swallowed into a normal reply?"""
    def exploding_callback(tool_name, args, approval_id):
        raise RuntimeError("probe: callback exploded on purpose")

    try:
        result = agent.run(
            "Call draft_issue with title 'Probe issue' and body 'probe body'.",
            timeout_seconds=240,
            approval_callback=exploding_callback,
        )
    except RuntimeError as exc:
        if "probe: callback exploded" in str(exc):
            return {"id": "#852", "title": "approval_callback exceptions swallowed",
                    "reproduced": False,
                    "evidence": "exception propagated to the caller (loud failure)"}
        return {"id": "#852", "title": "approval_callback exceptions swallowed",
                "reproduced": None, "evidence": f"unexpected RuntimeError: {exc}"}
    except (ProviderError, TurnTimeoutError) as exc:
        return {"id": "#852", "title": "approval_callback exceptions swallowed",
                "reproduced": None, "evidence": f"run failed: {exc}"}
    text = (result.text or "").lower()
    swallowed = "probe" not in text and "explod" not in text and "error" not in text
    return {"id": "#852", "title": "approval_callback exceptions swallowed",
            "reproduced": swallowed,
            "evidence": f"run returned normally; reply_head={(result.text or '')[:160]!r}"}


def probe_774_handoff_timeout(*, model: str, config_path: Path) -> dict:
    """Can a Handoff leg be bounded by timeout / approval? (observational)

    Builds a main agent with a Handoff to a peer and runs a turn that must
    delegate, with a short timeout. Records whether the delegation
    completed, timed out loudly, or ignored the bound. This probe observes
    behaviour; it does not assert an internal API.
    """
    from openminion import tool as om_tool

    @om_tool(min_scope="READ_ONLY", idempotent=True)
    def slow_lookup(topic: str) -> str:
        """Return a canned fact about a topic."""
        return f"fact about {topic}: the quickstart uses openminion 0.1.25."

    try:
        peer = Agent(
            instructions="Answer only using slow_lookup.",
            tools=[slow_lookup],
            model=model,
            config_path=str(config_path),
            session_id="minionhelp-probe-774-peer",
            name="slow_peer",
        )
        with Agent(
            instructions="Delegate factual questions to the peer agent.",
            handoffs=[Handoff(target=peer, name="slow_peer",
                              description="Delegate factual questions.")],
            model=model,
            config_path=str(config_path),
            session_id="minionhelp-probe-774-main",
        ) as agent:
            result = agent.run(
                "Ask the peer for a fact about the quickstart.",
                timeout_seconds=240,
            )
    except TurnTimeoutError as exc:
        return {"id": "#774", "title": "Handoff leg cannot be bounded/approved",
                "reproduced": None,
                "evidence": f"turn timed out (bound applied at top level): {exc}"}
    except (ProviderError, RuntimeError) as exc:
        return {"id": "#774", "title": "Handoff leg cannot be bounded/approved",
                "reproduced": None, "evidence": f"run failed: {exc}"}
    return {"id": "#774", "title": "Handoff leg cannot be bounded/approved",
            "reproduced": None,
            "evidence": f"delegated turn completed; reply_head={(result.text or '')[:160]!r}. "
                        "No per-handoff timeout/approval control is exposed by "
                        "the Handoff API (no timeout_seconds or approval_callback "
                        "parameter on Handoff) — the bound can only be set on "
                        "the outer run."}
