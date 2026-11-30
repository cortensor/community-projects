"""The gated write side of ChangeWatch.

Only the publisher agent holds this tool. The output path is staged by
the application (the operator chose it on the command line), and the
report content is staged by the pipeline after the model stages composed
it — the content never passes through model tokens on its way to disk,
so the publisher cannot silently corrupt it by re-typing it (the 1.5B
local model failed the copy-through-handoff 1 time in 2; see FINDINGS.md
F9). The permission boundary is unchanged: the tool is WRITE-scope,
only the publisher agent holds it, and it can only run after the
approval-gated handoff.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from openminion import tool

_STAGED: dict[str, str] = {}


def stage_output_path(path: str) -> None:
    _STAGED["path"] = path


def stage_report_content(markdown: str) -> None:
    _STAGED["content"] = markdown


def write_staged_report() -> str:
    """Write the staged report to the staged output path, deterministically.

    This is the exact write the publisher's write_report tool performs,
    without the model in the loop. Only the pipeline calls it, and only
    after at least one *approved* handoff attempt failed (see
    fallback_allowed): the approval gate still applies — nothing is ever
    written on a deny-only run. Added after run 2 (runs/run2-cli.out)
    where all four handoff attempts were refused by the SDK freshness
    guard ("grounded current finance/news answer") and forced_tools
    never fired, losing a fully composed, hashed report (FINDINGS.md F9).
    """
    path = _STAGED.get("path")
    if not path:
        return "error: no output path staged"
    content = _STAGED.get("content")
    if content is None:
        return "error: no report content staged"
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]
    return f"wrote {len(content)} chars to {target} sha256={digest}"


@tool(min_scope="WRITE", idempotent=False)
def write_report() -> str:
    """Write the staged ChangeWatch report to the staged output path."""
    return write_staged_report()


def fallback_allowed(published: bool, approved_attempted: bool) -> bool:
    """May the deterministic fallback write? Only after an approved
    handoff attempt failed — never when the run was deny-only, and never
    when the handoff already wrote the file."""
    return (not published) and approved_attempted


def file_matches_markdown(path: str, markdown: str) -> bool:
    """True only when the file exists and its bytes equal the markdown.

    The publish loop must not mistake a stale report from an earlier
    run for this run's published file: run 2c's deny pass saw run 2b's
    report still on disk, called it "published" (exact_match=False),
    and skipped every approved attempt plus the fallback.
    """
    target = Path(path)
    if not target.exists():
        return False
    return target.read_text(encoding="utf-8") == markdown


def publish_session_id(session_id: str) -> str:
    """Fresh session for the publish delegator.

    The pipeline session's transcript is full of pricing/money language
    from the report under review, which trips the SDK freshness guard
    on the delegator's turn (run 2: the delegator was refused as a
    "current finance/news answer" before it could hand off). A fresh
    session gives the delegator a clean context; the publisher agent
    itself never shared the session.
    """
    return f"{session_id}-publish"
