"""The EvidenceDesk verification workflow.

Pipeline (one claim, one or more sources):

1. Deterministic grounding bundle: exact quotes with offsets, figure
   consistency, freshness, duplicate check against cross-session memory.
2. Model synthesis (real provider only), two turns, same session:
   a gatherer ``Agent`` whose prompt contains no source text must call
   the read-only ``extract_quotes`` / ``check_figures`` tools to see
   evidence; then a verdict ``Agent`` with ``output_type=EvidenceVerdict``
   synthesises the structured verdict from the retrieved quotes. Cited
   quotes are re-verified at their offsets; a quote that does not check
   out is dropped and confidence is cut.
3. Independent review: a bounded ``subagent`` reviewer re-checks the verdict
   against the quotes (typed ``ReviewerOpinion``). With the echo provider
   this is a deterministic offset re-check, labelled as such.
4. The claim is recorded in duplicate memory.
5. Optional submission packet: writing it is a ``WRITE_SAFE`` tool call
   gated by human approval. Denied approval writes nothing.

Every step degrades honestly: provider failures, validation failures and the
echo provider all fall back to the deterministic draft with the mode labelled
in the result, never silently dressed up as a model verdict.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from openminion import (
    Agent,
    AgentOutputValidationError,
    ProviderError,
    TurnTimeoutError,
    subagent,
)

from . import grounding, tools as desk_tools
from .config import ProviderSettings, settings_from_env, write_config
from .grounding import Source
from .memory_store import ClaimMemory
from .models import EvidenceVerdict, ReviewerOpinion

ApprovalCallback = Callable[[str, dict, str], bool]

GATHERER_INSTRUCTIONS = """\
You are the EvidenceDesk gatherer. You are given a claim and a list of
source documents. You do NOT have the source text yet: the read-only
tools are the only way to see it.

Required workflow:
1. Call extract_quotes(source_id, claim) for every source_id listed,
   using the exact claim text.
2. Call check_figures(claim) with the exact claim text.
3. Reply with a short evidence summary: the exact quotes the tool
   returned (with offsets) and the figure-check result. Do not judge
   the claim yet; a separate verdict step does that.
"""

VERDICT_INSTRUCTIONS = """\
You are EvidenceDesk, a claim-verification agent for evidence-mining work.
A gatherer agent has already retrieved evidence with the read-only tools;
you are given the claim, the exact quotes it retrieved (with character
offsets), and deterministic figure/freshness/duplicate checks.

Rules:
- Judge only from the quotes given. A claim is "supported" only if a
  quote states it directly and every figure in the claim appears in the
  sources.
- If any claim figure is absent from the sources, verdict is "unsupported".
- If the duplicate check says is_duplicate, verdict is "duplicate".
- If the source is stale and nothing fresher supports the claim, "stale".
- Cite quotes exactly as given, with their offsets. Never invent a quote.
- Final answer: ONLY a JSON object matching the EvidenceVerdict schema.
  The first character must be "{" and the last "}". No markdown, no
  headings, no code fence, no prose. Shape:
  {"verdict": "supported|unsupported|duplicate|stale", "confidence": 0.0,
   "supporting_quotes": [{"source_id": "...", "text": "...",
                          "start": 0, "end": 0}],
   "figure_check": {"claim_figures": [], "matched_figures": [],
                    "mismatched_figures": [], "consistent": true},
   "freshness": {"newest_source_date": null, "age_hours": null,
                 "window_hours": 36.0, "stale": false, "note": "..."},
   "duplicate": {"is_duplicate": false, "similarity": 0.0,
                 "matched_claim": null, "matched_verdict": null,
                 "risk": "low"},
   "reasoning": "..."}
"""

REVIEWER_INSTRUCTIONS = """\
You are an independent reviewer. You receive a claim, a verdict, and the exact
quotes cited for it. Decide whether the quotes genuinely support the verdict.
Output only JSON: {"agree": bool, "reason": str, "issues": [str]}. No tools.
"""


@dataclass
class VerificationResult:
    claim: str
    verdict: EvidenceVerdict
    reviewer: ReviewerOpinion
    mode: str  # "model" | "deterministic-fallback" | "duplicate-memory"
    provider: str
    packet_path: str | None = None
    packet_written: bool = False
    approval_requested: bool = False
    stats: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "claim": self.claim,
            "mode": self.mode,
            "provider": self.provider,
            "verdict": self.verdict.model_dump(),
            "reviewer": self.reviewer.model_dump(),
            "packet_path": self.packet_path,
            "packet_written": self.packet_written,
            "approval_requested": self.approval_requested,
            "stats": self.stats,
            "notes": self.notes,
        }


def deterministic_draft(
    claim: str,
    sources: list[Source],
    memory: ClaimMemory,
    *,
    reference_time: datetime | None = None,
    window_hours: float = 36.0,
) -> EvidenceVerdict:
    quotes = [
        quote
        for source in sources
        for quote in grounding.extract_quotes(claim, source)
    ]
    figures = grounding.check_figures(claim, sources)
    freshness = grounding.assess_freshness(
        sources, reference_time=reference_time, window_hours=window_hours
    )
    duplicate = memory.check_duplicate(claim)

    if duplicate.is_duplicate:
        verdict, confidence = "duplicate", 0.95
        reasoning = (
            f"Near-duplicate of a previously verified claim "
            f"(similarity {duplicate.similarity:.2f}): {duplicate.matched_claim!r}"
        )
    elif not figures.consistent:
        verdict, confidence = "unsupported", 0.9
        reasoning = (
            f"Claim figure(s) {figures.mismatched_figures} do not appear in "
            f"any source; source figures are "
            f"{[f for s in sources for f in grounding.extract_figures(s.text)]}."
        )
    elif not quotes:
        verdict, confidence = "unsupported", 0.8
        reasoning = "No source sentence shares meaningful content with the claim."
    elif freshness.stale:
        verdict, confidence = "stale", 0.75
        reasoning = f"Quotes support the claim but the source is stale. {freshness.note}"
    else:
        verdict, confidence = "supported", 0.9
        reasoning = (
            f"{len(quotes)} exact quote(s) support the claim, all claim "
            f"figures appear in the sources, and the source is fresh."
        )
    return EvidenceVerdict(
        verdict=verdict,
        confidence=confidence,
        supporting_quotes=quotes,
        figure_check=figures,
        freshness=freshness,
        duplicate=duplicate,
        reasoning=reasoning,
    )


def _reverify_quotes(verdict: EvidenceVerdict, sources: list[Source]) -> list[str]:
    """Drop model-cited quotes whose offsets do not check out. Returns notes."""
    by_id = {s.source_id: s for s in sources}
    kept, notes = [], []
    for quote in verdict.supporting_quotes:
        if not quote.source_id:
            # Re-derive the source by exact text+offset match.
            for source in sources:
                if quote.verify_against(source.text):
                    quote.source_id = source.source_id
                    break
        source = by_id.get(quote.source_id)
        if source is not None and quote.verify_against(source.text):
            kept.append(quote)
        else:
            notes.append(
                f"Dropped unverifiable quote from {quote.source_id} "
                f"at [{quote.start}:{quote.end}]: {quote.text[:80]!r}"
            )
    if notes:
        verdict.supporting_quotes = kept
        verdict.confidence = round(min(verdict.confidence, 0.5), 3)
    return notes


def _deterministic_review(verdict: EvidenceVerdict, sources: list[Source]) -> ReviewerOpinion:
    by_id = {s.source_id: s for s in sources}
    issues = [
        f"Quote from {q.source_id} does not match source at [{q.start}:{q.end}]"
        for q in verdict.supporting_quotes
        if q.source_id not in by_id or not q.verify_against(by_id[q.source_id].text)
    ]
    if verdict.verdict == "supported" and not verdict.supporting_quotes:
        issues.append("Verdict is 'supported' but cites no quotes.")
    if verdict.verdict == "supported" and not verdict.figure_check.consistent:
        issues.append("Verdict is 'supported' but figures are inconsistent.")
    return ReviewerOpinion(
        agree=not issues,
        reason=(
            "Deterministic reviewer: all cited quotes verified "
            "at their offsets and verdict/figure logic is consistent."
            if not issues
            else "Deterministic reviewer found problems."
        ),
        issues=issues,
    )


def render_packet(result: VerificationResult) -> str:
    v = result.verdict
    lines = [
        "# EvidenceDesk submission packet",
        "",
        f"**Claim:** {result.claim}",
        f"**Verdict:** {v.verdict} (confidence {v.confidence:.2f})",
        f"**Mode:** {result.mode} via {result.provider}",
        f"**Reasoning:** {v.reasoning}",
        "",
        "## Supporting quotes (exact, with offsets)",
    ]
    for q in v.supporting_quotes:
        lines.append(f"- [{q.source_id} @{q.start}:{q.end}] \"{q.text}\"")
    lines += [
        "",
        "## Checks",
        f"- Figures: claim={v.figure_check.claim_figures} "
        f"matched={v.figure_check.matched_figures} "
        f"mismatched={v.figure_check.mismatched_figures}",
        f"- Freshness: {v.freshness.note}",
        f"- Duplicate: risk={v.duplicate.risk} similarity={v.duplicate.similarity}",
        f"- Reviewer agree={result.reviewer.agree}: {result.reviewer.reason}",
    ]
    return "\n".join(lines) + "\n"


def build_gather_prompt(claim: str, sources: list[Source]) -> str:
    """Prompt for the gatherer turn.

    Deliberately contains no source text and no pre-extracted quotes: the
    model must call ``extract_quotes`` / ``check_figures`` to see evidence,
    so the read-only tools are genuinely exercised (round-1 runs injected
    the whole grounding bundle into a single typed-output turn and
    recorded ``tool_calls: 0``; round-2 single-turn tool+typed attempts
    made the model reply in markdown / wrong-shape JSON, so gathering and
    typed synthesis are separate turns — see BUILDING_BLOCKS_TESTED).
    """
    source_list = [
        {"source_id": s.source_id, "origin": s.origin, "chars": len(s.text)}
        for s in sources
    ]
    return (
        "Gather evidence for this claim from the listed sources.\n\n"
        f"Claim: {claim}\n\n"
        f"Sources:\n{json.dumps(source_list, indent=2)}\n\n"
        "Call extract_quotes(source_id, claim) for every source above, "
        "then check_figures(claim). Reply with the exact quotes returned "
        "(with offsets) and the figure-check result."
    )


def build_verdict_prompt(
    claim: str, sources: list[Source], draft: EvidenceVerdict
) -> str:
    """Prompt for the typed verdict turn: retrieved quotes + checks."""
    bundle = {
        "claim": claim,
        "retrieved_quotes": [q.model_dump() for q in draft.supporting_quotes],
        "figure_check": draft.figure_check.model_dump(),
        "freshness": draft.freshness.model_dump(),
        "duplicate": draft.duplicate.model_dump(),
    }
    return (
        "Verify this claim from the retrieved evidence.\n"
        + json.dumps(bundle, indent=2)
        + "\nReturn ONLY the EvidenceVerdict JSON object (first character "
        "'{', no markdown/headings/code fence), citing the quotes above "
        "exactly and copying figure_check/freshness/duplicate as given."
    )


def verify_claim(
    claim: str,
    source_origins: list[str],
    *,
    memory: ClaimMemory,
    settings: ProviderSettings | None = None,
    workdir: str | Path = ".evidence-desk",
    session_id: str = "evidencedesk-main",
    reference_time: datetime | None = None,
    window_hours: float = 36.0,
    packet_path: str | None = None,
    approval_callback: ApprovalCallback | None = None,
    timeout_seconds: float = 240,
    pace_seconds: float = 0.0,
) -> VerificationResult:
    settings = settings or settings_from_env()
    sources = [grounding.read_source(origin) for origin in source_origins]
    desk_tools.register_sources(sources)
    draft = deterministic_draft(
        claim, sources, memory,
        reference_time=reference_time, window_hours=window_hours,
    )
    notes: list[str] = []
    stats: dict = {}

    # Duplicate short-circuit: memory answers before any model spend.
    if draft.duplicate.is_duplicate:
        result = VerificationResult(
            claim=claim, verdict=draft,
            reviewer=_deterministic_review(draft, sources),
            mode="duplicate-memory", provider=settings.describe(),
            notes=["Duplicate detected from cross-session memory; no model call made."],
        )
        memory.record(claim, draft.verdict, [s.source_id for s in sources])
        return _maybe_write_packet(result, packet_path, approval_callback, settings, workdir, session_id, timeout_seconds)

    verdict, mode = draft, "deterministic-fallback"
    reviewer = _deterministic_review(draft, sources)

    config_path = write_config(settings, workdir)

    try:
        if settings.is_real_model:
            # Turn 1 — gatherer: tools only, no typed output. The prompt
            # has no source text, so the model must call extract_quotes /
            # check_figures to see evidence. forced_tools is deliberately
            # not used (finding 3: forcing breaks approval and typed
            # turns); the prompt + tool descriptions drive the calls.
            with Agent(
                instructions=GATHERER_INSTRUCTIONS,
                tools=desk_tools.READ_ONLY_TOOLS,
                session_id=session_id,
                config_path=str(config_path),
            ) as gatherer:
                gather_run = gatherer.run(
                    build_gather_prompt(claim, sources),
                    timeout_seconds=timeout_seconds,
                )
            stats["gatherer"] = gather_run.stats
            if not (gather_run.stats or {}).get("tool_calls"):
                notes.append(
                    "Gatherer made no tool calls despite the tool-first "
                    "prompt; deterministic grounding used for quotes."
                )
            if pace_seconds:
                time.sleep(pace_seconds)

            # Turn 2 — verdict: typed output only. Combining tool calls
            # and output_type in one turn made the model reply in
            # markdown / wrong-shape JSON (observed live, round 2), so
            # synthesis is a separate typed turn over the retrieved
            # quotes. Same session_id: session continuity is exercised.
            with Agent(
                instructions=VERDICT_INSTRUCTIONS,
                tools=[],
                output_type=EvidenceVerdict,
                session_id=session_id,
                config_path=str(config_path),
            ) as agent:
                prompt = build_verdict_prompt(claim, sources, draft)
                run = None
                for attempt in range(3):
                    try:
                        run = agent.run(
                            prompt if attempt == 0 else compact,
                            timeout_seconds=timeout_seconds,
                        )
                        break
                    except AgentOutputValidationError:
                        if attempt == 2:
                            raise
                        notes.append(
                            f"Model reply {attempt + 1} was not valid "
                            "verdict JSON; retried with a compact prompt."
                        )
                        if pace_seconds:
                            time.sleep(pace_seconds)
                    compact = (
                        f"Claim: {claim}\n"
                        f"Quotes: {json.dumps([q.model_dump() for q in draft.supporting_quotes])}\n"
                        f"figure_check: {json.dumps(draft.figure_check.model_dump())}\n"
                        f"freshness: {json.dumps(draft.freshness.model_dump())}\n"
                        f"duplicate: {json.dumps(draft.duplicate.model_dump())}\n"
                        "Reply with ONLY the EvidenceVerdict JSON object "
                        "(first character '{', no markdown/headings/code "
                        "fence), citing the quotes above exactly."
                    )
                verdict = run.output
                stats["agent"] = run.stats
                # Deterministic checks stay authoritative for duplicate/figures.
                verdict.duplicate = draft.duplicate
                verdict.figure_check = draft.figure_check
                verdict.freshness = draft.freshness
                notes.extend(_reverify_quotes(verdict, sources))
                if not verdict.supporting_quotes:
                    verdict.supporting_quotes = draft.supporting_quotes
                mode = "model"

                if pace_seconds:
                    time.sleep(pace_seconds)
                try:
                    reviewer_agent = subagent(
                        agent,
                        instructions=REVIEWER_INSTRUCTIONS,
                        tools=[],
                        output_type=ReviewerOpinion,
                        name="reviewer",
                    )
                    review_run = reviewer_agent.run(
                        json.dumps(
                            {
                                "claim": claim,
                                "verdict": verdict.verdict,
                                "reasoning": verdict.reasoning,
                                "quotes": [q.model_dump() for q in verdict.supporting_quotes],
                            },
                            indent=2,
                        ),
                        timeout_seconds=timeout_seconds,
                    )
                    reviewer = review_run.output
                    stats["reviewer"] = review_run.stats
                except (ProviderError, TurnTimeoutError,
                        AgentOutputValidationError) as exc:
                    # A reviewer failure must not discard a valid model
                    # verdict (observed live: reviewer reply was non-JSON
                    # and the whole run fell back). Deterministic review
                    # still re-checks every quote at its offset.
                    notes.append(
                        f"Model reviewer failed ({type(exc).__name__}); "
                        "deterministic reviewer used, model verdict kept."
                    )
                    reviewer = _deterministic_review(verdict, sources)
        else:
            # Echo provider: exercise the runtime/session path, but the
            # verdict is the deterministic draft, labelled as such. Echo
            # cannot call tools or produce schema JSON (findings 1-2).
            with Agent(
                instructions=GATHERER_INSTRUCTIONS,
                tools=desk_tools.READ_ONLY_TOOLS,
                session_id=session_id,
                config_path=str(config_path),
            ) as agent:
                run = agent.run(
                    f"EvidenceDesk echo wiring check for claim: {claim}",
                    timeout_seconds=timeout_seconds,
                )
                stats["agent"] = run.stats
                notes.append(
                    "Echo provider: no model called; verdict is the "
                    "deterministic grounding draft."
                )
    except (ProviderError, TurnTimeoutError, AgentOutputValidationError) as exc:
        notes.append(
            f"Model path failed ({type(exc).__name__}: {str(exc)[:240]}); "
            "fell back to the deterministic draft."
        )
        verdict, mode = draft, "deterministic-fallback"
        reviewer = _deterministic_review(draft, sources)

    result = VerificationResult(
        claim=claim, verdict=verdict, reviewer=reviewer, mode=mode,
        provider=settings.describe(), stats=stats, notes=notes,
    )
    memory.record(claim, verdict.verdict, [s.source_id for s in sources])
    return _maybe_write_packet(
        result, packet_path, approval_callback, settings, workdir,
        session_id, timeout_seconds, pace_seconds=pace_seconds,
    )


def _maybe_write_packet(
    result: VerificationResult,
    packet_path: str | None,
    approval_callback: ApprovalCallback | None,
    settings: ProviderSettings,
    workdir: str | Path,
    session_id: str,
    timeout_seconds: float,
    pace_seconds: float = 0.0,
) -> VerificationResult:
    if not packet_path:
        return result
    result.packet_path = packet_path
    content = render_packet(result)
    approve = approval_callback or (lambda *_: False)
    result.approval_requested = True
    if not approve("write_packet", {"path": packet_path, "content": content}, "evidencedesk-packet"):
        result.notes.append("Human approval denied; packet was not written.")
        return result

    if settings.is_real_model:
        # Let the model perform the write through the WRITE_SAFE tool so the
        # runtime approval gate is exercised end to end. The callback here
        # re-approves the exact action the human already approved above.
        if pace_seconds:
            time.sleep(pace_seconds)
        config_path = write_config(settings, workdir)
        try:
            with Agent(
                instructions=(
                    "You save submission packets using the write_packet tool. "
                    "Always call it when asked to save a packet, with the exact "
                    "path and content given."
                ),
                tools=[desk_tools.write_packet],
                session_id=session_id,
                config_path=str(config_path),
            ) as agent:
                run = agent.run(
                    f"Please save a packet: path={packet_path}\ncontent:\n{content}",
                    timeout_seconds=timeout_seconds,
                    approval_callback=lambda *_: True,
                )
                result.stats["packet"] = run.stats
        except (ProviderError, TurnTimeoutError) as exc:
            result.notes.append(
                f"Model packet-write failed ({type(exc).__name__}); "
                "writing directly after human approval."
            )
    existing = Path(packet_path)
    if not existing.exists() or existing.read_text(encoding="utf-8") != content:
        # Echo provider (model cannot call tools), model write did not
        # land, or it landed truncated (observed live: provider error
        # mid-write left a header-only packet): the human already
        # approved this exact write, so do it directly and say so.
        target = Path(packet_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        if settings.is_real_model:
            result.notes.append("Packet written directly after approval (model tool write did not land intact).")
        else:
            result.notes.append("Packet written directly after approval (echo provider cannot call tools).")
    result.packet_written = Path(packet_path).exists()
    return result
