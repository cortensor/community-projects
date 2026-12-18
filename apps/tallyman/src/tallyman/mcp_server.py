"""Tallyman over MCP (stdio): lets any MCP client, including an OpenMinion agent, ask what is verified.

    openminion mcp add tallyman --cwd <tallyman checkout> --command tallyman mcp

Read-only by design: the server reports recorded verdicts and reports and the release-board summary. Running
probes or posting stays in the CLI, where the approval policy applies.
"""
from __future__ import annotations

from collections import Counter

from . import store
from .report import comment_markdown


def build_server():
    from mcp.server.mcpserver import MCPServer
    from mcp.types import ToolAnnotations

    # Declared read-only, idempotent and closed-world, so MCP clients (OpenMinion derives tool risk from these
    # hints) can call them without a write confirmation.
    read_only = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)

    server = MCPServer(
        name="tallyman",
        instructions=("Tallyman records whether shipped openminion fixes behave as the maintainer's acceptance note "
                      "asks on the published PyPI wheel, with the previous release as a negative control."),
    )

    @server.tool(name="tallyman_verdict", annotations=read_only, description="Recorded release-acceptance verdict for one openminion issue.")
    def tallyman_verdict(issue: int) -> dict:
        v, case = store.read_verdict(issue), store.read_case(issue)
        if not v or not case:
            return {"issue": issue, "verdict": None, "note": "not verified yet; run `tallyman verify` for it"}
        return {"issue": issue, "title": case.title, "verdict": v.verdict, "r_prev": v.r_prev, "r_fix": v.r_fix,
                "reasons": v.reasons[:4], "decided_at": v.decided_at,
                "checks": [{"id": c.id, "claim": c.claim, "passed_on_fix": c.passed, "defect_check": c.bug_specific,
                            "scope": c.scope} for c in (v.fix.checks if v.fix else [])]}

    @server.tool(name="tallyman_report", annotations=read_only, description="Closure-ready markdown report for one verified issue.")
    def tallyman_report(issue: int) -> str:
        v, case = store.read_verdict(issue), store.read_case(issue)
        return comment_markdown(v, case) if v and case else f"#{issue} has no recorded verdict."

    @server.tool(name="tallyman_board", annotations=read_only, description="Counts per verdict and the issues in each, across all recorded results.")
    def tallyman_board() -> dict:
        vs = store.all_verdicts()
        by: dict[str, list[int]] = {}
        for v in vs:
            by.setdefault(v.verdict, []).append(v.issue)
        return {"total": len(vs), "counts": dict(Counter(v.verdict for v in vs)), "issues": by}

    return server


def main() -> None:
    build_server().run("stdio")
