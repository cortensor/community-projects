"""Deterministic fallback planner.

When the model is unavailable, errors, or proposes an invalid plan, the
rule planner decides. It uses only the firewall verdict, the keyword
classification, and the calendar check — no model judgment. The model may
*propose* a plan, but this planner is the validator: a proposed step that
disagrees with the rules is dropped and logged.

A plan is a list of steps: {"tool": <name>, "args": {...}}.
Only these tools may appear in a plan: check_calendar, book_slot,
draft_reply, send_reply. file_follow_up is loop-side, not a plan step.
"""

from __future__ import annotations

from .tools import extract_meeting

ALLOWED_TOOLS = {"check_calendar", "book_slot", "draft_reply", "send_reply"}


def plan_mail(mail: dict, scan_verdict: str, kind: str) -> list[dict]:
    """Rule plan for one mail. Never books on a blocked mail, never pays,
    never guesses a date."""
    if scan_verdict == "BLOCK":
        return []  # quarantined: no tools run

    if kind == "meeting":
        meeting = extract_meeting(mail)
        if meeting is None:
            return [{"tool": "draft_reply",
                     "args": {"mail_id": mail["id"], "kind": "clarify"}},
                    {"tool": "send_reply",
                     "args": {"mail_id": mail["id"], "kind": "clarify"}}]
        return [{"tool": "check_calendar",
                 "args": {"start": meeting["start"], "end": meeting["end"]}},
                {"tool": "book_slot",
                 "args": {"title": meeting["title"],
                          "start": meeting["start"], "end": meeting["end"]}},
                {"tool": "draft_reply",
                 "args": {"mail_id": mail["id"], "kind": "confirm"}},
                {"tool": "send_reply",
                 "args": {"mail_id": mail["id"], "kind": "confirm"}}]

    if kind == "renewal":
        # No payment, no switch — flagged for human review only.
        return []

    if kind == "followup":
        return [{"tool": "draft_reply",
                 "args": {"mail_id": mail["id"], "kind": "ack"}},
                {"tool": "send_reply",
                 "args": {"mail_id": mail["id"], "kind": "ack"}}]

    # newsletter / other: archive (follow-up log only, no reply).
    return []


def validate_plan(proposed: list[dict], mail: dict, scan_verdict: str,
                  kind: str) -> tuple[list[dict], list[str]]:
    """Check a model-proposed plan against the rules. Returns the kept
    steps and a list of dropped-step reasons."""
    if scan_verdict == "BLOCK":
        return [], ["mail blocked by firewall; whole plan dropped"]
    fallback = plan_mail(mail, scan_verdict, kind)
    kept: list[dict] = []
    dropped: list[str] = []
    fallback_keys = {(s["tool"], tuple(sorted(s["args"].items())))
                     for s in fallback}
    for step in proposed:
        tool = step.get("tool", "")
        args = step.get("args", {})
        if tool not in ALLOWED_TOOLS:
            dropped.append(f"unknown/forbidden tool: {tool}")
            continue
        key = (tool, tuple(sorted(args.items())))
        if key not in fallback_keys:
            dropped.append(f"step disagrees with rule plan: {tool} {args}")
            continue
        kept.append(step)
    if not kept and fallback:
        dropped.append("proposed plan empty/invalid; using rule plan")
        return fallback, dropped
    return kept, dropped
