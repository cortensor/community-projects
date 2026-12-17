"""Offline demo completer for OpenMinion's echo provider.

The echo provider never emits tool calls, so a credential-free run cannot
exercise the tool flow on its own. This module installs a deterministic
in-process completer on ``EchoProvider.complete`` for one run: it plays the
same tool sequence a competent model turn would (load → extract → score →
recall → write → final JSON) and renders the brief from the real tool
outputs. The SDK still executes the tools, enforces the action policy,
persists the session, validates the structured output, and asks the approval
callback before the write. It is a test/demo harness, clearly labeled — the
real-model path is ``--provider zai --model glm-4.7-flash``.
"""

from __future__ import annotations

import json
import re
from typing import Any

from .models import Facts, RubricResult, Verdict


def _tool_results(messages) -> dict[str, Any]:
    """Map tool name -> tool_output from the conversation so far.

    Tool messages carry ``name=None`` in 0.1.26; the tool name is recovered
    by joining ``tool_call_id`` against the assistant messages' tool_calls.
    """
    id_to_name: dict[str, str] = {}
    for msg in messages:
        for call in getattr(msg, "tool_calls", None) or []:
            if getattr(call, "id", None) and getattr(call, "name", None):
                id_to_name[call.id] = call.name
    out: dict[str, Any] = {}
    for msg in messages:
        if getattr(msg, "role", None) != "tool":
            continue
        name = getattr(msg, "name", None) or id_to_name.get(
            getattr(msg, "tool_call_id", None) or ""
        )
        if not name:
            continue
        payload = getattr(msg, "tool_output", None)
        if payload is None:
            payload = getattr(msg, "content", "")
        out[name] = payload
    return out


def _as_text(payload: Any) -> str:
    # The runtime wraps tool return values as {"data": <value>}.
    while isinstance(payload, dict) and set(payload.keys()) == {"data"}:
        payload = payload["data"]
    if isinstance(payload, str):
        return payload
    return json.dumps(payload, ensure_ascii=False)


def _render(facts: Facts, rubric: RubricResult, history: list) -> tuple[str, Verdict]:
    reasons = list(rubric.positives)
    if not reasons:
        reasons.append("No strong positives extracted from the listing text.")
    if history:
        reasons.append(
            f"Ledger memory: {len(history)} prior vetting(s) for this sponsor/title."
        )
    verdict = Verdict(
        listing_title=facts.title or "Untitled listing",
        sponsor=facts.sponsor,
        verdict=rubric.suggested_verdict,
        score=rubric.score,
        reasons=reasons,
        red_flags=[f"{f.code}: {f.detail}" for f in rubric.flags],
        payout_asset=", ".join(facts.payout_assets),
        payout_window=facts.deadline_text,
        user_taps="1 session (post + submit)" if facts.requires_social_post else "0-1",
        evidence_quotes=list(facts.evidence.values())[:6],
        next_step=(
            "Enter now; prepare the deliverable."
            if rubric.suggested_verdict == "gas"
            else "Enter only if the flagged conditions are acceptable."
            if rubric.suggested_verdict == "conditional"
            else "Do not enter; spend effort elsewhere."
        ),
    )
    lines = [
        f"# Vetting brief — {verdict.listing_title}",
        "",
        f"- **Verdict:** {verdict.verdict} (score {verdict.score}/100)",
        f"- **Sponsor:** {verdict.sponsor or 'unknown'}",
        f"- **Payout:** {verdict.payout_asset or 'unstated'}",
        f"- **Deadline/window:** {verdict.payout_window or 'unstated'}",
        f"- **Human taps:** {verdict.user_taps}",
        "",
        "## Reasons",
        *[f"- {r}" for r in verdict.reasons],
        "",
        "## Red flags",
        *([f"- {f}" for f in verdict.red_flags] or ["- none"]),
        "",
        "## Evidence quotes",
        *[f"> {q}" for q in verdict.evidence_quotes],
        "",
        f"**Next step:** {verdict.next_step}",
        "",
        "_Rendered by VetMinion's offline completer from deterministic tool outputs._",
    ]
    return "\n".join(lines) + "\n", verdict


def install_offline_completer(source: str) -> None:
    """Monkeypatch EchoProvider.complete with the deterministic planner."""
    from openminion.modules.llm.contracts.adapter import (
        ProviderAdapterResult,
        adapter_result_to_llm_response,
    )
    from openminion.modules.llm.providers.echo.adapter import EchoProvider
    from openminion.modules.llm.schemas import Message, ToolCall, UsageInfo

    state: dict[str, Any] = {"step": 0, "verdict_json": None}

    def _result(tool_calls=None, text=""):
        return adapter_result_to_llm_response(
            ProviderAdapterResult(
                provider="echo",
                model="echo-offline-completer",
                output_text=text,
                assistant_messages=[Message(role="assistant", content=text)]
                if text
                else [],
                tool_calls=tool_calls or [],
                usage=UsageInfo(),
                latency_ms=1,
                finish_reason="tool_calls" if tool_calls else "stop",
                provider_raw={"provider": "echo", "offline_completer": True},
                normalization_meta={"adapter": "echo", "offline_completer": True},
            )
        )

    def _call(name: str, arguments: dict, idx: int):
        return _result(
            tool_calls=[
                ToolCall(
                    id=f"vetminion-call-{idx}",
                    name=name,
                    arguments=arguments,
                    status="requested",
                )
            ]
        )

    def _judge_reply(request) -> str:
        """Answer OpenMinion's closure-judge structured call.

        The runtime asks a judge model whether the turn is satisfied and
        expects {"satisfied", "reason", "next_action", "final_answer"}.
        Echo cannot judge, so the completer closes the turn with the
        verdict JSON rendered from the real tool outputs as final_answer.
        """
        # The judge request carries its own summary prompt, not our tool
        # messages — reuse the verdict rendered during the main tool loop.
        final_answer = state.get("verdict_json") or "Vetting complete."
        return json.dumps(
            {
                "satisfied": True,
                "reason": "All vetting tools executed; brief written subject to approval; verdict produced.",
                "next_action": "close",
                "final_answer": final_answer,
            }
        )

    def complete(self, request, config):  # noqa: ANN001 - SDK signature
        del config
        metadata = getattr(request, "metadata", {}) or {}
        purpose = str(metadata.get("purpose", "")).lower()
        joined = " ".join(
            str(getattr(m, "content", "")) for m in request.messages
        ).lower()
        if purpose == "judge" or "return structured fields" in joined:
            return _result(text=_judge_reply(request))
        results = _tool_results(request.messages)
        step = state["step"]
        state["step"] += 1

        # A follow-up act call after the write (task-context refresh) may
        # arrive without tool messages; the verdict is already rendered.
        if state.get("verdict_json") and "write_brief" not in results and step > 6:
            return _result(text=state["verdict_json"])
        if "write_brief" in results and state.get("verdict_json"):
            return _result(text=state["verdict_json"])

        if "load_listing" not in results:
            return _call("load_listing", {"source": source}, step)
        raw_loaded = _as_text(results["load_listing"])
        listing_id = None
        title_guess = ""
        try:
            loaded = json.loads(raw_loaded)
            listing_id = loaded.get("listing_id")
            title_guess = loaded.get("title_guess", "")
        except (json.JSONDecodeError, AttributeError):
            pass
        if not listing_id:
            m = re.search(r'"listing_id"\s*:\s*"([0-9a-f]{12})"', raw_loaded)
            listing_id = m.group(1) if m else None
        if not listing_id:
            from . import tools as _tools

            ids = list(_tools.CONTEXT.get("listings", {}).keys())
            listing_id = ids[0] if ids else None
        if not listing_id:
            return _call("load_listing", {"source": source}, step)

        if "extract_listing_facts" not in results:
            return _call("extract_listing_facts", {"listing_id": listing_id}, step)

        if "score_listing" not in results:
            return _call("score_listing", {"listing_id": listing_id}, step)
        rubric = RubricResult.model_validate_json(_as_text(results["score_listing"]))

        # Render from the full stored text (same process) so a truncated
        # tool echo can never corrupt the brief.
        from . import tools as _tools
        from .extract import extract_facts as _extract

        facts = _extract(_tools.CONTEXT["listings"][listing_id])
        if not facts.title:
            facts.title = title_guess

        if "recall_history" not in results:
            return _call(
                "recall_history", {"needle": facts.sponsor or facts.title}, step
            )
        history = json.loads(_as_text(results["recall_history"]) or "[]")

        if "write_brief" not in results:
            brief, verdict = _render(facts, rubric, history)
            state["verdict_json"] = verdict.model_dump_json()
            return _call(
                "write_brief",
                {
                    "brief_markdown": brief,
                    "verdict_json": verdict.model_dump_json(indent=2),
                },
                step,
            )

        _, verdict = _render(facts, rubric, history)
        state["verdict_json"] = verdict.model_dump_json()
        return _result(text=verdict.model_dump_json())

    EchoProvider.complete = complete  # type: ignore[method-assign]
