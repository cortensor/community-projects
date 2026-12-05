"""Grounding checks: every note must cite real commits from the range."""

from __future__ import annotations

from dataclasses import dataclass, field

from .gitdata import Commit
from .models import ReleaseNotes


@dataclass
class GroundingReport:
    unknown_shas: list[str] = field(default_factory=list)
    uncovered: list[Commit] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.unknown_shas and not self.uncovered

    def feedback(self) -> str:
        parts = []
        if self.unknown_shas:
            parts.append(
                "These cited commits are not in the release range, remove or fix them: "
                + ", ".join(self.unknown_shas)
            )
        if self.uncovered:
            parts.append(
                "These commits are not covered by any item, add them: "
                + "; ".join(f"{c.short} {c.subject}" for c in self.uncovered)
            )
        return " ".join(parts)


def _match(cited: str, commits: list[Commit]) -> Commit | None:
    cited = cited.strip().lower()
    if len(cited) < 7:
        return None
    for commit in commits:
        if commit.sha.lower().startswith(cited):
            return commit
    return None


def check_grounding(notes: ReleaseNotes, commits: list[Commit]) -> GroundingReport:
    report = GroundingReport()
    covered: set[str] = set()
    for item in notes.items:
        for cited in item.commits:
            hit = _match(cited, commits)
            if hit is None:
                if cited not in report.unknown_shas:
                    report.unknown_shas.append(cited)
            else:
                covered.add(hit.sha)
    report.uncovered = [c for c in commits if c.sha not in covered]
    return report


def drop_ungrounded(notes: ReleaseNotes, commits: list[Commit]) -> ReleaseNotes:
    """Keep only citations that resolve; drop items left with none."""
    items = []
    for item in notes.items:
        good = [c.short for cited in item.commits if (c := _match(cited, commits))]
        if good:
            items.append(item.model_copy(update={"commits": sorted(set(good))}))
    return notes.model_copy(update={"items": items})


def is_breaking(commit: Commit) -> bool:
    """Conventional Commits markers: `type!:` subject or a BREAKING CHANGE footer."""
    head = commit.subject.split(":", 1)[0]
    return head.endswith("!") or "BREAKING CHANGE" in commit.body or "BREAKING-CHANGE" in commit.body


def enforce_breaking(notes: ReleaseNotes, commits: list[Commit]) -> tuple[ReleaseNotes, list[str]]:
    """Promote items that cite a breaking commit, so a model can't bury one under chores."""
    promoted: list[str] = []
    items = []
    for item in notes.items:
        hits = [c for cited in item.commits if (c := _match(cited, commits)) and is_breaking(c)]
        if hits and item.category != "breaking":
            promoted += [c.short for c in hits]
            item = item.model_copy(update={"category": "breaking"})
        items.append(item)
    return notes.model_copy(update={"items": items}), promoted
