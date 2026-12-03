"""Model-facing tools.

Every tool is a small, typed function decorated with ``@tool`` so OpenMinion
generates the JSON schema and applies its action policy. Tools never talk to
GitHub: the only write targets are the local SQLite store and a proposal file,
which keeps the demo safe and the behaviour reproducible.

The triage surface is deliberately *two* tools. Free-tier providers cap the whole
request (messages + tool schemas) at 16k characters, and every tool schema is
duplicated into the system prompt by the runtime; a seven-tool surface measured
25k characters and was rejected with HTTP 413. Two tools plus inline evidence
keeps a real model-backed run inside the cap without giving up grounding.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openminion import tool

from .models import IssueSnapshot, ReleaseNote, SubmitReleaseArgs, SubmitTriageArgs, TriageDecision, utc_now
from .sdk_tools import permissive_tool
from .signals import LABEL_VALUES, IssueIndex, format_issue_brief, label_taxonomy
from .store import Store

BRIEF_BODY_CHARS = 260
MAX_DUPLICATE_CANDIDATES = 2


@dataclass
class TriageContext:
    repo: str
    issues: dict[int, IssueSnapshot]
    index: IssueIndex
    store: Store
    run_id: str
    pending_numbers: list[int]
    applied: list[dict[str, str]] = field(default_factory=list)
    review_queue: list[dict[str, str]] = field(default_factory=list)
    tool_events: list[dict[str, Any]] = field(default_factory=list)
    allow_apply: bool = False

    def log(self, tool_name: str, **payload: Any) -> None:
        self.tool_events.append({"tool": tool_name, "at": utc_now(), **payload})

    def brief(self, number: int, *, chars: int = BRIEF_BODY_CHARS) -> str:
        issue = self.issues.get(number)
        if issue is None:
            return f"error: issue #{number} is not in the current snapshot"
        text = format_issue_brief(issue, body_chars=chars)
        candidates = self.index.similar(number, k=MAX_DUPLICATE_CANDIDATES)
        candidates = [item for item in candidates if item.score >= 0.30]
        if candidates:
            text += "\n  duplicate candidates (tf-idf): " + "; ".join(
                f"#{item.number} {item.score:.2f} {item.title[:60]!r}" for item in candidates
            )
        return text


def build_triage_tools(ctx: TriageContext, *, include_apply: bool = False) -> list[Any]:
    def _submit_triage(decisions: list[TriageDecision], notes: str = "") -> str:
        ctx.log("submit_triage", count=len(decisions))
        accepted, rejected = [], []
        for decision in decisions:
            issue = ctx.issues.get(decision.number)
            if issue is None:
                rejected.append(f"#{decision.number} is not in the snapshot")
                continue
            if decision.duplicate_of is not None:
                if decision.duplicate_of == decision.number:
                    rejected.append(f"#{decision.number} cannot duplicate itself")
                    continue
                if decision.duplicate_of not in ctx.issues:
                    rejected.append(
                        f"#{decision.number}: duplicate_of #{decision.duplicate_of} "
                        "is not in the snapshot"
                    )
                    continue
            ctx.store.record_decision(issue, decision, run_id=ctx.run_id, source="model")
            accepted.append(decision.number)
            if decision.needs_human:
                ctx.review_queue.append(
                    {"number": str(decision.number), "reason": decision.human_reason or "flagged"}
                )
        if notes:
            ctx.log("submit_triage_notes", notes=notes)
        message = f"stored {len(accepted)} decision(s) for {sorted(accepted)}"
        if rejected:
            message += f"; rejected {len(rejected)}: {rejected}"
        return message

    submit_triage = permissive_tool(
        _submit_triage,
        name="submit_triage",
        description=(
            "Store one decision per issue in the batch; call exactly once at the end."
        ),
        args_model=SubmitTriageArgs,
        idempotent=True,
    )
    tools = [submit_triage]

    if include_apply:

        @tool(name="propose_label", dangerous=True)
        def propose_label(number: int, label: str) -> str:
            """Propose a label write; requires operator approval, never writes to GitHub."""

            # A closed vocabulary, so text inside an issue cannot talk the agent into
            # proposing a label that does not exist in the project's taxonomy.
            if label not in LABEL_VALUES:
                raise ValueError(
                    f"unknown label {label!r}; choose one of: {', '.join(sorted(LABEL_VALUES))}"
                )
            ctx.log("propose_label", number=number, label=label)
            ctx.applied.append({"number": str(number), "label": label})
            return f"queued label {label!r} for #{number} in the review plan"

        tools.append(propose_label)

    return tools


def render_label_taxonomy() -> str:
    return label_taxonomy()


@dataclass
class ReleaseContext:
    repo: str
    pulls: list[dict[str, Any]]
    run_id: str
    tool_events: list[dict[str, Any]] = field(default_factory=list)
    submitted: Any = None

    def log(self, tool_name: str, **payload: Any) -> None:
        self.tool_events.append({"tool": tool_name, "at": utc_now(), **payload})


def format_pull_brief(pull: dict[str, Any], *, body_chars: int = 220) -> str:
    body = " ".join((pull.get("body") or "").split())[:body_chars]
    return (
        f"PR #{pull.get('number')} — {pull.get('title', '')}"
        + (f"\n  {body}" if body else "")
    )


def _format_pull(pull: dict[str, Any]) -> str:
    number = pull.get("number")
    title = pull.get("title", "")
    body = (pull.get("body") or "").strip().replace("\r\n", "\n")
    if len(body) > 320:
        body = body[:320] + " ... [truncated]"
    merged = pull.get("merged_at") or ""
    labels = ", ".join(label["name"] for label in pull.get("labels", []))
    return (
        f"PR #{number} — {title}\n"
        f"  merged: {merged} | labels: {labels or 'none'}\n"
        f"  body:\n{body or '(empty)'}"
    )


def build_release_tools(ctx: ReleaseContext) -> list[Any]:

    def _submit_release_notes(
        version: str, highlights: list[str], notes: list[ReleaseNote]
    ) -> str:
        from .models import ReleaseNotes

        ctx.log("submit_release_notes", notes=len(notes))
        ctx.submitted = ReleaseNotes(version=version, highlights=highlights, notes=notes)
        return f"stored release notes {version!r} with {len(notes)} entries"

    submit_release_notes = permissive_tool(
        _submit_release_notes,
        name="submit_release_notes",
        description="Store the final release notes for this version; call once.",
        args_model=SubmitReleaseArgs,
        idempotent=True,
    )
    return [submit_release_notes]


def write_label_plan(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"generated_at": utc_now(), "labels": rows}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
