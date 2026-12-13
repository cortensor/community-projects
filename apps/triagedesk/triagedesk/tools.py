"""OpenMinion tool definitions for TriageDesk.

The read tools are declared ``min_scope="READ_ONLY"`` + ``idempotent=True`` so
OpenMinion's action policy runs them without a confirmation prompt.
``record_triage`` is deliberately a plain ``@tool`` (a write): under the
default policy it requires approval, which is how TriageDesk demonstrates
OpenMinion's permission gate — the host supplies an ``approval_callback``.
"""

from __future__ import annotations

import os
from pathlib import Path

from openminion import tool

from .store import Store


def make_store() -> Store:
    issues_dir = Path(os.environ.get("TRIAGEDESK_ISSUES_DIR", "sample_issues"))
    state_dir = Path(os.environ.get("TRIAGEDESK_STATE_DIR", "triage_state"))
    return Store(issues_dir=issues_dir, state_dir=state_dir)


@tool(min_scope="READ_ONLY", idempotent=True)
def list_issues() -> str:
    """List the issues that still need triage (id, title, author, date)."""
    store = make_store()
    pending = store.untriaged_issues()
    if not pending:
        return "No untriaged issues remain."
    lines = [f"{len(pending)} untriaged issue(s):"]
    for issue in pending:
        lines.append(
            f"- {issue.issue_id}: {issue.title} "
            f"(by {issue.author}, {issue.created})"
        )
    return "\n".join(lines)


@tool(min_scope="READ_ONLY", idempotent=True)
def read_issue(id: str) -> str:
    """Read the full text of one issue report.

    Call with id set to the issue id exactly as listed, e.g. id="ISSUE-101".
    (The parameter is named `id` — not `issue_id` — because that is the name
    models naturally pass; OpenMinion validates argument names strictly and
    rejects unknown ones instead of coercing them. See LEARNINGS.md.)
    """
    store = make_store()
    issue = store.get_issue(id)
    if issue is None:
        return f"No issue with id {id!r} exists."
    return (
        f"# {issue.issue_id}: {issue.title}\n"
        f"Author: {issue.author} · Created: {issue.created}\n\n{issue.body}"
    )


@tool()
def record_triage(
    id: str,
    category: str,
    priority: str,
    labels: str,
    summary: str,
    next_action: str,
) -> str:
    """Record the triage decision for one issue in the ledger.

    Call with id set to the issue id exactly as listed, e.g. id="ISSUE-101"
    (the parameter is named `id`, not `issue_id` — see read_issue).
    category: one of bug, feature, question, docs, other.
    priority: P0 (blocking/outage), P1 (major, workaround hard),
    P2 (real but not urgent), P3 (minor/cosmetic).
    labels: comma-separated short labels, e.g. "crash, android, sync".
    This is a write operation and requires approval under the default
    OpenMinion action policy.
    """
    store = make_store()
    label_list = [part.strip() for part in labels.split(",")]
    try:
        record = store.record_triage(
            issue_id=id,
            category=category,
            priority=priority,
            labels=label_list,
            summary=summary,
            next_action=next_action,
        )
    except ValueError as exc:
        return f"Could not record triage: {exc}"
    return (
        f"Recorded {record.issue_id} as {record.category}/{record.priority} "
        f"with labels {record.labels}."
    )


ALL_TOOLS = [list_issues, read_issue, record_triage]
