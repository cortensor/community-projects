"""Staged write proposals and the approval gate in front of them.

Issue Radar separates a *decision* from a *write*. ``submit_triage`` records the
decision and stages everything that would touch the outside world as a proposal
with status ``staged``:

* ``label``        — apply a taxonomy label to the issue
* ``reply_draft``  — write the formal reply draft to a local file
* ``send_reply``   — put the ready-to-paste reply into the local outbox

Each staged write is its own proposal with its own id and status, so denying
``send_reply`` never hides that ``write_reply_draft`` was already applied.

No tool that produced a proposal applies it. A gated write tool
(``apply_label`` / ``write_reply_draft`` / ``send_reply``) is declared
``min_scope="WRITE_SAFE"`` with ``dangerous=True``, so OpenMinion's ActionPolicy
resolves the call to REQUIRE_CONFIRMATION and asks the turn's
``approval_callback``:

* callback returns ``False`` -> OpenMinion answers DENY, the handler never runs,
  and this module records the proposal as ``denied`` with an approval event;
* callback returns ``True``  -> OpenMinion creates an allow-once grant
  (``max_uses=1``) and runs the handler once; the handler marks the proposal
  ``applied``. A second write is a new call and asks again.

Nothing in this module talks to GitHub. "Applying" writes a local review plan or
a local file a human can paste; the word "send" means writing the outbox entry.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Callable

from .models import IssueSnapshot, Proposal, TriageDecision, utc_now
from .signals import LABEL_VALUES
from .store import Store

GATED_TOOLS = ("apply_label", "write_reply_draft", "send_reply")


def _proposal_id(*, repo: str, number: int, issue_updated_at: str, kind: str, payload: dict[str, Any]) -> str:
    raw = json.dumps(
        [repo, number, issue_updated_at, kind, payload],
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:6]
    return f"{kind}-{number}-{digest}"


def stage_label_proposal(
    store: Store,
    *,
    repo: str,
    number: int,
    issue_updated_at: str = "",
    issue_title: str = "",
    label: str,
    rationale: str = "",
    run_id: str = "",
) -> Proposal:
    """Stage one label write. Does not apply it."""

    if label not in LABEL_VALUES:
        raise ValueError(
            f"unknown label {label!r}; choose one of: {', '.join(sorted(LABEL_VALUES))}"
        )
    payload = {"label": label}
    proposal = Proposal(
        proposal_id=_proposal_id(
            repo=repo,
            number=number,
            issue_updated_at=issue_updated_at,
            kind="label",
            payload=payload,
        ),
        repo=repo,
        number=number,
        issue_updated_at=issue_updated_at,
        issue_title=issue_title,
        kind="label",
        payload=payload,
        rationale=rationale,
        status="staged",
        created_at=utc_now(),
        run_id=run_id,
    )
    return store.stage_proposal(proposal)


def stage_decision_proposals(
    store: Store,
    *,
    repo: str,
    issue: IssueSnapshot | None = None,
    number: int | None = None,
    issue_updated_at: str | None = None,
    issue_title: str | None = None,
    decision: TriageDecision,
    run_id: str = "",
) -> list[Proposal]:
    """Stage the write proposals implied by one triage decision.

    A label proposal (the decision's category is in the label taxonomy) and a
    reply-draft proposal (the suggested reply) are staged; neither is applied.
    """

    resolved_number = issue.number if issue is not None else int(number or decision.number)
    resolved_updated = (
        issue.updated_at if issue is not None else (issue_updated_at or "")
    )
    resolved_title = issue.title if issue is not None else (issue_title or "")

    staged: list[Proposal] = []
    if decision.category in LABEL_VALUES:
        staged.append(
            stage_label_proposal(
                store,
                repo=repo,
                number=resolved_number,
                issue_updated_at=resolved_updated,
                issue_title=resolved_title,
                label=decision.category,
                rationale=decision.rationale,
                run_id=run_id,
            )
        )
    reply = decision.suggested_reply.strip()
    if reply:
        payload = {"body": reply}
        for kind in ("reply_draft", "send_reply"):
            proposal = Proposal(
                proposal_id=_proposal_id(
                    repo=repo,
                    number=resolved_number,
                    issue_updated_at=resolved_updated,
                    kind=kind,
                    payload=payload,
                ),
                repo=repo,
                number=resolved_number,
                issue_updated_at=resolved_updated,
                issue_title=resolved_title,
                kind=kind,  # type: ignore[arg-type]
                payload=payload,
                rationale=decision.rationale,
                status="staged",
                created_at=utc_now(),
                run_id=run_id,
            )
            staged.append(store.stage_proposal(proposal))
    return staged


class ApprovalGate:
    """The ``approval_callback`` OpenMinion calls for a gated write tool.

    The gate records every question it is asked (``allow_once`` or ``deny``) and
    turns a denial into a ``denied`` proposal. An approval only attaches the
    approval id: the proposal becomes ``applied`` when the tool handler actually
    runs, which OpenMinion does only after its own ActionPolicy allows the call.
    """

    def __init__(
        self,
        store: Store,
        *,
        operator: Callable[[str, dict[str, Any], str], bool] | None = None,
        echo: Callable[[str], None] = print,
    ) -> None:
        self.store = store
        self.operator = operator
        self.echo = echo

    def __call__(self, tool_name: str, payload: dict[str, Any], approval_id: str) -> bool:
        payload = dict(payload or {})
        proposal_id = str(payload.get("proposal_id") or "")
        self.echo(f"[approval] {tool_name} requested: approval_id={approval_id}")
        self.echo(json.dumps(payload, ensure_ascii=False)[:1200])
        if self.operator is None:
            approved = False
            operator_name = "none"
            self.echo("[approval] denied (no operator present)")
        else:
            approved = bool(self.operator(tool_name, payload, approval_id))
            operator_name = "operator"
            self.echo(f"[approval] {'allow_once' if approved else 'deny'}")
        decision = "allow_once" if approved else "deny"
        reason = f"{tool_name} {'allowed once' if approved else 'denied'} by approval_callback"
        self.store.record_approval(
            approval_id=approval_id,
            tool=tool_name,
            proposal_id=proposal_id,
            decision=decision,
            reason=reason,
            operator=operator_name,
        )
        if proposal_id:
            proposal = self.store.proposal(proposal_id)
            if proposal is not None:
                if approved:
                    self.store.update_proposal(
                        proposal_id, status="staged", reason=reason, approval_id=approval_id
                    )
                else:
                    self.store.update_proposal(
                        proposal_id, status="denied", reason=reason, approval_id=approval_id
                    )
        return approved


# -- local artifacts written by an applied proposal -------------------------
def reply_markdown(proposal: Proposal, *, outbox: bool) -> str:
    """The local file an approved reply proposal writes."""

    title = proposal.issue_title or f"issue #{proposal.number}"
    body = str(proposal.payload.get("body") or "").strip()
    header = "Ready-to-paste outbox entry" if outbox else "Reply draft"
    lines = [
        f"# {header} — #{proposal.number} {title}",
        "",
        f"- repo: `{proposal.repo}`",
        f"- proposal: `{proposal.proposal_id}` (approved by allow-once at {proposal.decided_at or utc_now()})",
        f"- approval id: `{proposal.approval_id or 'n/a'}`",
        "- Issue Radar never posts to GitHub. Paste this text yourself if the maintainer decides to reply.",
        "",
        "---",
        "",
        body,
        "",
    ]
    return "\n".join(lines)


def write_reply_file(out_dir: Path, proposal: Proposal, *, outbox: bool) -> Path:
    sub = "outbox" if outbox else "replies"
    path = out_dir / sub / f"{proposal.proposal_id}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(reply_markdown(proposal, outbox=outbox), encoding="utf-8")
    return path
