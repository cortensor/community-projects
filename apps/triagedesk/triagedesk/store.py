"""Core, model-free logic for TriageDesk.

Everything in this module is plain Python so it can be unit-tested without a
model, a network, or the OpenMinion runtime. The OpenMinion tools in
``triagedesk.tools`` are thin wrappers around these functions.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

CATEGORIES = ("bug", "feature", "question", "docs", "other")
PRIORITIES = ("P0", "P1", "P2", "P3")

_FRONT_MATTER = re.compile(r"^---\n(.*?)\n---\n(.*)$", re.DOTALL)


@dataclass
class Issue:
    issue_id: str
    title: str
    author: str
    created: str
    body: str
    path: Path


@dataclass
class TriageRecord:
    issue_id: str
    title: str
    category: str
    priority: str
    labels: list[str] = field(default_factory=list)
    summary: str = ""
    next_action: str = ""
    triaged_at: str = ""


def parse_issue(path: Path) -> Issue:
    text = path.read_text(encoding="utf-8")
    match = _FRONT_MATTER.match(text)
    meta: dict[str, str] = {}
    body = text.strip()
    if match:
        for line in match.group(1).splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                meta[key.strip()] = value.strip()
        body = match.group(2).strip()
    return Issue(
        issue_id=meta.get("id", path.stem),
        title=meta.get("title", path.stem),
        author=meta.get("author", "unknown"),
        created=meta.get("created", ""),
        body=body,
        path=path,
    )


class Store:
    """File-backed issue store plus an append-only triage ledger."""

    def __init__(self, issues_dir: Path, state_dir: Path) -> None:
        self.issues_dir = Path(issues_dir)
        self.state_dir = Path(state_dir)
        self.ledger_path = self.state_dir / "ledger.json"

    # -- issues ---------------------------------------------------------
    def all_issues(self) -> list[Issue]:
        if not self.issues_dir.exists():
            return []
        return [parse_issue(p) for p in sorted(self.issues_dir.glob("*.md"))]

    def get_issue(self, issue_id: str) -> Issue | None:
        for issue in self.all_issues():
            if issue.issue_id == issue_id:
                return issue
        return None

    def untriaged_issues(self) -> list[Issue]:
        done = {r.issue_id for r in self.records()}
        return [i for i in self.all_issues() if i.issue_id not in done]

    # -- ledger ---------------------------------------------------------
    def records(self) -> list[TriageRecord]:
        if not self.ledger_path.exists():
            return []
        raw = json.loads(self.ledger_path.read_text(encoding="utf-8"))
        return [TriageRecord(**row) for row in raw]

    def record_triage(
        self,
        issue_id: str,
        category: str,
        priority: str,
        labels: list[str],
        summary: str,
        next_action: str,
    ) -> TriageRecord:
        if category not in CATEGORIES:
            raise ValueError(f"category must be one of {CATEGORIES}, got {category!r}")
        if priority not in PRIORITIES:
            raise ValueError(f"priority must be one of {PRIORITIES}, got {priority!r}")
        issue = self.get_issue(issue_id)
        if issue is None:
            raise ValueError(f"unknown issue id: {issue_id!r}")
        if any(r.issue_id == issue_id for r in self.records()):
            raise ValueError(f"issue {issue_id} is already triaged")
        record = TriageRecord(
            issue_id=issue_id,
            title=issue.title,
            category=category,
            priority=priority,
            labels=[label.strip() for label in labels if label.strip()],
            summary=summary.strip(),
            next_action=next_action.strip(),
            triaged_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )
        rows = [r.__dict__ for r in self.records()] + [record.__dict__]
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.ledger_path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
        return record

    # -- digest ---------------------------------------------------------
    def render_digest(self) -> str:
        records = self.records()
        lines = ["# TriageDesk digest", ""]
        if not records:
            lines.append("No issues triaged yet.")
            return "\n".join(lines) + "\n"
        order = {p: i for i, p in enumerate(PRIORITIES)}
        records.sort(key=lambda r: (order[r.priority], r.issue_id))
        counts: dict[str, int] = {}
        for r in records:
            counts[r.category] = counts.get(r.category, 0) + 1
        summary = ", ".join(f"{k}: {v}" for k, v in sorted(counts.items()))
        lines.append(f"Triaged {len(records)} issue(s) — {summary}.")
        lines.append("")
        lines.append("| Priority | Issue | Category | Labels | Next action |")
        lines.append("| --- | --- | --- | --- | --- |")
        for r in records:
            labels = ", ".join(r.labels) if r.labels else "—"
            lines.append(
                f"| {r.priority} | {r.issue_id} — {r.title} | {r.category} "
                f"| {labels} | {r.next_action} |"
            )
        lines.append("")
        for r in records:
            lines.append(f"## {r.issue_id} — {r.title}")
            lines.append(f"- **Category:** {r.category} · **Priority:** {r.priority}")
            lines.append(f"- **Summary:** {r.summary}")
            lines.append(f"- **Next action:** {r.next_action}")
            lines.append("")
        return "\n".join(lines)
