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

from .models import (
    ApplyProposalArgs,
    IssueSnapshot,
    Proposal,
    ReleaseNote,
    SubmitReleaseArgs,
    SubmitTriageArgs,
    TriageDecision,
    utc_now,
)
from .proposals import (
    stage_decision_proposals,
    stage_label_proposal,
    write_reply_file,
)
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
    out_dir: Path | None = None
    staged: list[Proposal] = field(default_factory=list)

    def log(self, tool_name: str, **payload: Any) -> None:
        self.tool_events.append({"tool": tool_name, "at": utc_now(), **payload})

    def stage_decision_proposals(
        self, issue: IssueSnapshot, decision: TriageDecision
    ) -> list[Proposal]:
        """Stage the writes a decision implies; nothing is applied here."""

        staged = stage_decision_proposals(
            self.store,
            repo=self.repo,
            issue=issue,
            decision=decision,
            run_id=self.run_id,
        )
        self.staged.extend(staged)
        for proposal in staged:
            self.log(
                "stage_proposal",
                proposal_id=proposal.proposal_id,
                number=proposal.number,
                kind=proposal.kind,
            )
        return staged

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
            ctx.stage_decision_proposals(issue, decision)
            accepted.append(decision.number)
            if decision.needs_human:
                ctx.review_queue.append(
                    {"number": str(decision.number), "reason": decision.human_reason or "flagged"}
                )
        if notes:
            ctx.log("submit_triage_notes", notes=notes)
        message = f"stored {len(accepted)} decision(s) for {sorted(accepted)}, staged proposals for approval"
        if rejected:
            message += f"; rejected {len(rejected)}: {rejected}"
        return message

    submit_triage = permissive_tool(
        _submit_triage,
        name="submit_triage",
        description=(
            "Store one decision per issue in the batch and stage its label/reply "
            "proposals; call exactly once at the end."
        ),
        args_model=SubmitTriageArgs,
        idempotent=True,
    )
    tools = [submit_triage]

    if include_apply:

        @tool(name="propose_label", min_scope="WRITE_SAFE", idempotent=True)
        def propose_label(number: int, label: str) -> str:
            """Stage a label-write proposal. Applying it needs operator approval (apply_label)."""

            # A closed vocabulary, so text inside an issue cannot talk the agent into
            # proposing a label that does not exist in the project's taxonomy.
            if label not in LABEL_VALUES:
                raise ValueError(
                    f"unknown label {label!r}; choose one of: {', '.join(sorted(LABEL_VALUES))}"
                )
            issue = ctx.issues.get(number)
            proposal = stage_label_proposal(
                ctx.store,
                repo=ctx.repo,
                number=number,
                issue_updated_at=issue.updated_at if issue is not None else "",
                issue_title=issue.title if issue is not None else "",
                label=label,
                rationale="label proposed by the model; awaits operator approval",
                run_id=ctx.run_id,
            )
            ctx.staged.append(proposal)
            ctx.log("propose_label", number=number, label=label, proposal_id=proposal.proposal_id)
            return (
                f"staged label {label!r} for #{number} as proposal {proposal.proposal_id}; "
                "call apply_label after operator approval"
            )

        def _gated_proposal(proposal_id: str, *, kind: str, tool_name: str) -> Proposal:
            """A proposal this gated handler may apply.

            Defence in depth: besides OpenMinion's ActionPolicy gate, the handler
            itself refuses a proposal that has no recorded ``allow_once`` answer
            from the approval callback for this tool. A direct call to the handler
            (bypassing the runtime) therefore cannot apply a staged proposal.
            """

            proposal = ctx.store.proposal(proposal_id)
            if proposal is None:
                raise ValueError(f"unknown proposal_id {proposal_id!r}")
            if proposal.kind != kind:
                raise ValueError(
                    f"proposal {proposal_id!r} is a {proposal.kind} proposal, not {kind}"
                )
            if proposal.status == "denied":
                raise ValueError(f"proposal {proposal_id!r} was denied by the approver")
            approval = ctx.store.approval(proposal.approval_id)
            if (
                approval is None
                or approval.decision != "allow_once"
                or approval.proposal_id != proposal_id
                or approval.tool != tool_name
            ):
                raise ValueError(
                    f"proposal {proposal_id!r} has no allow-once approval for {tool_name}; "
                    "it stays staged until the approval callback approves it"
                )
            return proposal

        def _apply_label(proposal_id: str) -> str:
            proposal = _gated_proposal(proposal_id, kind="label", tool_name="apply_label")
            if proposal.status == "applied":
                return f"proposal {proposal_id} was already applied"
            label = str(proposal.payload.get("label") or "")
            if label not in LABEL_VALUES:
                raise ValueError(f"proposal {proposal_id!r} carries an unknown label {label!r}")
            ctx.store.update_proposal(
                proposal_id,
                status="applied",
                reason="label applied to the review plan after allow-once approval",
                approval_id=proposal.approval_id,
            )
            ctx.applied.append(
                {"number": str(proposal.number), "label": label, "proposal_id": proposal_id}
            )
            ctx.log("apply_label", proposal_id=proposal_id, number=proposal.number, label=label)
            return (
                f"applied label {label!r} to #{proposal.number} in the label plan "
                f"(proposal {proposal_id}); GitHub was not touched"
            )

        def _write_reply_draft(proposal_id: str) -> str:
            proposal = _gated_proposal(
                proposal_id, kind="reply_draft", tool_name="write_reply_draft"
            )
            out_dir = ctx.out_dir or Path("artifacts")
            path = write_reply_file(out_dir, proposal, outbox=False)
            ctx.store.update_proposal(
                proposal_id,
                status="applied",
                reason=f"reply draft written to {path.name} after allow-once approval",
                approval_id=proposal.approval_id,
            )
            ctx.log("write_reply_draft", proposal_id=proposal_id, number=proposal.number, path=str(path))
            return (
                f"wrote reply draft {path} for #{proposal.number} (proposal {proposal_id}); "
                "nothing was posted"
            )

        def _send_reply(proposal_id: str) -> str:
            proposal = _gated_proposal(proposal_id, kind="send_reply", tool_name="send_reply")
            out_dir = ctx.out_dir or Path("artifacts")
            path = write_reply_file(out_dir, proposal, outbox=True)
            ctx.store.update_proposal(
                proposal_id,
                status="applied",
                reason=f"reply placed in the outbox at {path.name} after allow-once approval",
                approval_id=proposal.approval_id,
            )
            ctx.log("send_reply", proposal_id=proposal_id, number=proposal.number, path=str(path))
            return (
                f"wrote outbox entry {path} for #{proposal.number} (proposal {proposal_id}); "
                "Issue Radar does not post to GitHub, so a human sends it"
            )

        # Three gated write tools. WRITE_SAFE marks them as local writes;
        # dangerous=True + the config rule ``ask`` make OpenMinion's ActionPolicy
        # require confirmation, which routes to the turn's approval_callback.
        tools.append(propose_label)
        tools.append(
            permissive_tool(
                _apply_label,
                name="apply_label",
                description=(
                    "Apply a staged label proposal to the local label plan. "
                    "Requires operator approval (allow once or deny)."
                ),
                args_model=ApplyProposalArgs,
                min_scope="WRITE_SAFE",
                dangerous=True,
                idempotent=False,
            )
        )
        tools.append(
            permissive_tool(
                _write_reply_draft,
                name="write_reply_draft",
                description=(
                    "Write a staged reply proposal as a formal draft file. "
                    "Requires operator approval (allow once or deny)."
                ),
                args_model=ApplyProposalArgs,
                min_scope="WRITE_SAFE",
                dangerous=False,
                idempotent=False,
            )
        )
        tools.append(
            permissive_tool(
                _send_reply,
                name="send_reply",
                description=(
                    "Put a staged reply proposal into the local outbox for a human to send. "
                    "Requires operator approval (allow once or deny)."
                ),
                args_model=ApplyProposalArgs,
                min_scope="WRITE_SAFE",
                dangerous=False,
                idempotent=False,
            )
        )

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
