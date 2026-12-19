"""Report rendering. Everything a maintainer reads is generated here."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from .models import ApprovalEvent, Proposal, RunRecord, Severity, StoredDecision
from .store import Store

SEVERITY_ORDER = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}


def _table(rows: Iterable[StoredDecision]) -> str:
    header = "| # | Issue | Category | Sev | Area | Dup | Conf | Needs info |"
    divider = "|---|-------|----------|-----|------|-----|------|------------|"
    lines = [header, divider]
    for row in rows:
        decision = row.decision
        title = row.issue_title.replace("|", "\\|")
        if len(title) > 62:
            title = title[:59] + "..."
        dup = f"#{decision.duplicate_of}" if decision.duplicate_of else "—"
        lines.append(
            f"| #{row.number} | {title} | {decision.category} | {decision.severity} "
            f"| {decision.area} | {dup} | {decision.confidence:.2f} "
            f"| {'yes' if decision.needs_info else 'no'} |"
        )
    return "\n".join(lines)


def _proposal_detail(proposal: Proposal) -> str:
    if proposal.kind == "label":
        return f"label `{proposal.payload.get('label', '')}`"
    body = " ".join(str(proposal.payload.get("body", "")).split())
    if len(body) > 72:
        body = body[:69] + "..."
    return f"reply: {body}"


def _proposals_section(proposals: list[Proposal]) -> list[str]:
    lines = ["## Staged proposals (human approval gate)"]
    if not proposals:
        lines.append("_No write proposals were staged in this run._")
        lines.append("")
        return lines
    lines.append("| Proposal | # | Kind | Status | Detail |")
    lines.append("|---|---|---|---|---|")
    for proposal in proposals:
        lines.append(
            f"| `{proposal.proposal_id}` | #{proposal.number} | {proposal.kind} | "
            f"**{proposal.status}** | {_proposal_detail(proposal).replace('|', '|\\|')} |"
        )
    counts: dict[str, int] = {}
    for proposal in proposals:
        counts[proposal.status] = counts.get(proposal.status, 0) + 1
    lines.append("")
    lines.append(
        "Counts: "
        + " · ".join(f"{status}: {counts.get(status, 0)}" for status in ("staged", "applied", "denied"))
        + ". Applying a proposal requires the gated write tool and an allow-once answer "
        "from the approval callback; nothing is written to GitHub."
    )
    lines.append("")
    return lines


def _approvals_section(approvals: list[ApprovalEvent]) -> list[str]:
    if not approvals:
        return []
    lines = ["## Approval decisions"]
    for event in reversed(approvals):
        lines.append(
            f"- `{event.approval_id}` — {event.tool} `{event.proposal_id}` -> "
            f"**{event.decision}** ({event.reason})"
        )
    lines.append("")
    return lines


def render_triage_report(
    *,
    repo: str,
    run: RunRecord,
    decisions: list[StoredDecision],
    pending_before: int,
    review_queue: list[dict[str, str]],
    label_plan: list[dict[str, str]] | None = None,
    proposals: list[Proposal] | None = None,
    approvals: list[ApprovalEvent] | None = None,
) -> str:
    counts = Counter(row.decision.severity for row in decisions)
    categories = Counter(row.decision.category for row in decisions)
    duplicates = [row for row in decisions if row.decision.duplicate_of]
    urgent = sorted(
        (row for row in decisions if row.decision.severity in ("P0", "P1")),
        key=lambda row: SEVERITY_ORDER[row.decision.severity],
    )
    ordered = sorted(
        decisions,
        key=lambda row: (SEVERITY_ORDER[row.decision.severity], row.number),
    )

    parts: list[str] = []
    parts.append(f"# Issue Radar report — {repo}")
    parts.append(
        f"_Run `{run.run_id}` · {run.finished_at or run.started_at} · "
        f"model `{run.model}` · session `{run.session_id}`_"
    )
    if pending_before == 0:
        parts.append(
            f"**0** new decisions — every issue in the snapshot already has a current "
            f"decision ({len(decisions)} shown below)."
        )
    else:
        parts.append(
            f"**{len(decisions)}** decision(s) for **{pending_before}** pending issue(s): "
            + ", ".join(f"{sev} × {counts.get(sev, 0)}" for sev in ("P0", "P1", "P2", "P3"))
            + "."
        )
    if run.calls:
        parts.append(
            f"Model calls: **{run.calls}** · tool calls: **{run.tool_calls}** · "
            f"tokens in/out: **{run.input_tokens}/{run.output_tokens}** · "
            f"wall time: **{run.duration_ms / 1000:.0f}s**"
        )
    parts.append("")

    parts.append("## Triage table")
    parts.append(_table(ordered) if ordered else "_No decisions in this run._")
    parts.append("")

    if urgent:
        parts.append("## Needs attention")
        for row in urgent:
            decision = row.decision
            parts.append(
                f"### #{row.number} {row.issue_title} — **{decision.severity}**, "
                f"{decision.category}/{decision.area}"
            )
            parts.append(f"- Why: {decision.rationale}")
            parts.append(f"- Suggested reply: {decision.suggested_reply}")
            parts.append("")

    if duplicates:
        parts.append("## Duplicate candidates")
        for row in duplicates:
            parts.append(
                f"- #{row.number} → #{row.decision.duplicate_of} "
                f"(confidence {row.decision.confidence:.2f}) — {row.decision.rationale}"
            )
        parts.append("")

    if categories:
        parts.append("## Mix")
        parts.append(
            " · ".join(f"{name}: {count}" for name, count in sorted(categories.items()))
        )
        parts.append("")

    if review_queue:
        parts.append("## Queued for a human")
        for item in review_queue:
            parts.append(f"- #{item['number']}: {item['reason']}")
        parts.append("")

    if proposals is not None:
        parts.extend(_proposals_section(proposals))
    if approvals:
        parts.extend(_approvals_section(approvals))

    if label_plan is not None:
        parts.append("## Label plan (not applied)")
        if label_plan:
            for item in label_plan:
                parts.append(f"- #{item['number']}: `{item['label']}`")
        else:
            parts.append("_No label writes were proposed._")
        parts.append("")

    return "\n".join(parts).strip() + "\n"


def render_change_since(last_run: RunRecord | None, decisions: list[StoredDecision]) -> str:
    if last_run is None:
        return "First recorded run for this repository."
    new_numbers = {row.number for row in decisions}
    return (
        f"Previous run `{last_run.run_id}` finished {last_run.finished_at} "
        f"with {last_run.triaged} decision(s). This run touched {len(new_numbers)} "
        f"issue(s): {', '.join(f'#{n}' for n in sorted(new_numbers)) or 'none'}."
    )


def render_status(store: Store, repo: str) -> str:
    decisions = store.decisions_for(repo)
    last = store.last_run(repo, "triage")
    counts = Counter(row.decision.severity for row in decisions.values())
    lines = [
        f"# Issue Radar status — {repo}",
        f"- Issues with a stored decision: **{len(decisions)}**",
        f"- Severity mix: " + ", ".join(f"{k} {counts.get(k, 0)}" for k in ("P0", "P1", "P2", "P3")),
        f"- Runs recorded: **{store.run_count(repo)}**",
    ]
    if last:
        lines.append(
            f"- Last triage: `{last.run_id}` at {last.finished_at} "
            f"({last.triaged} decided, {last.skipped} already current)"
        )
    versions = store.release_note_versions(repo)
    if versions:
        lines.append(f"- Release notes stored for: {', '.join(versions)}")
    return "\n".join(lines) + "\n"


def write_run_artifacts(
    out_dir: Path,
    run: RunRecord,
    markdown: str,
    decisions: list[StoredDecision],
    extra: dict[str, Any] | None = None,
) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    md_path = out_dir / f"triage-{run.run_id}.md"
    json_path = out_dir / f"triage-{run.run_id}.json"
    md_path.write_text(markdown, encoding="utf-8")
    payload = {
        "run": run.model_dump(),
        "decisions": [row.model_dump() for row in decisions],
        **(extra or {}),
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return md_path, json_path
