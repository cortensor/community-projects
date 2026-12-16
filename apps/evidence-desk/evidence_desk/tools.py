"""OpenMinion tools exposed to the agent.

Read-only grounding tools are classified ``READ_ONLY`` so the runtime policy
lets them run without prompting. The packet writer is ``WRITE_SAFE``: the
runtime asks the approval callback before it executes, and a denial means
the file is never touched (verified against openminion 0.1.25).
"""
from __future__ import annotations

import json
from pathlib import Path

from openminion import tool

from . import grounding
from .grounding import Source

# Sources for the current verification run, keyed by source_id. The workflow
# populates this before starting the agent so tool arguments stay small and
# serialisable (the model passes IDs, not whole documents).
SOURCE_REGISTRY: dict[str, Source] = {}


def register_sources(sources: list[Source]) -> None:
    SOURCE_REGISTRY.clear()
    SOURCE_REGISTRY.update({s.source_id: s for s in sources})


@tool(min_scope="READ_ONLY", idempotent=True)
def list_sources() -> str:
    """List the source documents available for this verification."""
    return json.dumps(
        [
            {"source_id": s.source_id, "origin": s.origin, "chars": len(s.text)}
            for s in SOURCE_REGISTRY.values()
        ]
    )


@tool(min_scope="READ_ONLY", idempotent=True)
def extract_quotes(source_id: str, claim: str) -> str:
    """Extract exact supporting quotes (with character offsets) for a claim.

    This is the only way to see source text: quotes returned here are the
    only quotes you may cite in a verdict. Call it for every source_id
    before judging.
    """
    source = SOURCE_REGISTRY[source_id]
    quotes = grounding.extract_quotes(claim, source)
    return json.dumps([q.model_dump() for q in quotes])


@tool(min_scope="READ_ONLY", idempotent=True)
def extract_figures(source_id: str) -> str:
    """Extract every figure (amounts, percentages) mentioned in a source."""
    source = SOURCE_REGISTRY[source_id]
    return json.dumps(grounding.extract_figures(source.text))


@tool(min_scope="READ_ONLY", idempotent=True)
def check_figures(claim: str) -> str:
    """Check every figure in a claim against all registered sources.

    Returns JSON with claim_figures, matched_figures, mismatched_figures
    and consistent. Call this before judging a claim that contains numbers.
    """
    result = grounding.check_figures(claim, list(SOURCE_REGISTRY.values()))
    return json.dumps(result.model_dump())


@tool(min_scope="WRITE_SAFE", idempotent=False)
def write_packet(path: str, content: str) -> str:
    """Write the final submission packet file. Requires human approval."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return f"wrote {target} ({len(content)} chars)"


READ_ONLY_TOOLS = [list_sources, extract_quotes, extract_figures, check_figures]
ALL_TOOLS = [*READ_ONLY_TOOLS, write_packet]
