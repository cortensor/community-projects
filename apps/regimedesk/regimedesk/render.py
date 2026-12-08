"""Render a RegimeBriefing as Markdown (human-readable desk note)."""

from __future__ import annotations

from typing import Any


def render_markdown(
    briefing: dict[str, Any],
    *,
    verdict: dict[str, Any] | None = None,
    generated_at: str = "",
    provider_label: str = "",
) -> str:
    lines: list[str] = []
    lines.append(f"# Market Regime Briefing — {briefing.get('regime', 'Neutral')}")
    meta = []
    if generated_at:
        meta.append(f"Generated: {generated_at}")
    if provider_label:
        meta.append(f"Model path: {provider_label}")
    meta.append(f"Confidence: {briefing.get('confidence', 'low')}")
    meta.append(f"Saved to store: {'yes' if briefing.get('saved') else 'no'}")
    lines.append("")
    lines.append(" · ".join(meta))
    lines.append("")
    lines.append(f"**{briefing.get('headline', '')}**")
    lines.append("")
    lines.append("## Evidence")
    for item in briefing.get("evidence") or []:
        lines.append(f"- {item}")
    if verdict and verdict.get("votes"):
        lines.append("")
        lines.append("## Signal votes")
        lines.append("")
        lines.append("| Signal | Value | Vote | Reading |")
        lines.append("|---|---|---|---|")
        for vote in verdict["votes"]:
            lines.append(
                f"| {vote.get('signal')} | {vote.get('value')}{vote.get('unit')} "
                f"| {str(vote.get('vote')).replace('_', '-')} | {vote.get('reading')} |"
            )
    lines.append("")
    lines.append("## What changed")
    lines.append("")
    lines.append(str(briefing.get("what_changed") or ""))
    lines.append("")
    lines.append("## Skeptic check")
    lines.append("")
    lines.append(str(briefing.get("skeptic_summary") or ""))
    lines.append("")
    lines.append("## Desk response")
    lines.append("")
    lines.append(str(briefing.get("desk_response") or ""))
    lines.append("")
    lines.append("## Watch items")
    for item in briefing.get("watch_items") or []:
        lines.append(f"- {item}")
    lines.append("")
    lines.append(f"_{briefing.get('disclaimer', '')}_")
    lines.append("")
    return "\n".join(lines)
