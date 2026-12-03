"""Deterministic signals: tokenising, duplicate candidates, cheap heuristics.

The model gets these as *evidence*, never as the final answer. Keeping this
layer deterministic is what makes the workflow repeatable: the same snapshot
produces the same candidate pairs on every machine.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Iterable, Sequence

from .models import IssueSnapshot

STOPWORDS = frozenset(
    """a an and are as at be but by can cant cannot do does dont error for from
    get got has have how i if in into is it its just like make me my need no not
    of on or our out please problem see should so some that the their there
    these this to too up us use used using want was we were what when where
    which while why will with without work works would you your""".split()
)

REPRO_MARKERS = (
    "steps to reproduce",
    "reproduce",
    "repro:",
    "expected behavior",
    "actual behavior",
    "traceback",
    "stack trace",
    "minimal example",
    "command:",
    "version:",
)


def tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9][a-z0-9_.:/-]{1,}", text.lower())
    return [token.strip("._-/:") for token in tokens if token not in STOPWORDS]


def _tf(tokens: Sequence[str]) -> Counter[str]:
    return Counter(token for token in tokens if len(token) > 1)


@dataclass(frozen=True)
class Similarity:
    number: int
    title: str
    score: float
    shared: tuple[str, ...]


class IssueIndex:
    """TF-IDF cosine index over issue titles and bodies (pure Python)."""

    def __init__(self, issues: Sequence[IssueSnapshot]) -> None:
        self.issues = list(issues)
        self._vectors: dict[int, dict[str, float]] = {}
        self._idf: dict[str, float] = {}
        self._build()

    def _build(self) -> None:
        tokenised = {
            issue.number: tokenize(f"{issue.title} {issue.title} {issue.body}")
            for issue in self.issues
        }
        document_frequency: Counter[str] = Counter()
        for tokens in tokenised.values():
            document_frequency.update(set(tokens))
        total = max(1, len(tokenised))
        self._idf = {
            token: math.log((1 + total) / (1 + df)) + 1.0
            for token, df in document_frequency.items()
        }
        for number, tokens in tokenised.items():
            counts = _tf(tokens)
            vector = {
                token: (1 + math.log(count)) * self._idf.get(token, 1.0)
                for token, count in counts.items()
            }
            norm = math.sqrt(sum(value * value for value in vector.values())) or 1.0
            self._vectors[number] = {token: value / norm for token, value in vector.items()}

    def similar(self, number: int, *, k: int = 3) -> list[Similarity]:
        vector = self._vectors.get(number)
        if not vector:
            return []
        results: list[Similarity] = []
        for other, candidate in self._vectors.items():
            if other == number:
                continue
            score = sum(
                weight * candidate.get(token, 0.0) for token, weight in vector.items()
            )
            if score <= 0:
                continue
            shared = tuple(
                sorted(
                    (token for token in vector if token in candidate),
                    key=lambda token: -vector[token] * candidate[token],
                )[:4]
            )
            issue = next(item for item in self.issues if item.number == other)
            results.append(Similarity(other, issue.title, round(score, 3), shared))
        results.sort(key=lambda item: item.score, reverse=True)
        return results[:k]

    def duplicate_candidates(self, *, threshold: float = 0.42) -> list[Similarity]:
        """Pairs above ``threshold`` across the whole snapshot, best first."""

        seen: set[tuple[int, int]] = set()
        pairs: list[Similarity] = []
        for issue in self.issues:
            for match in self.similar(issue.number, k=3):
                key = tuple(sorted((issue.number, match.number)))
                if key in seen or match.score < threshold:
                    continue
                seen.add(key)
                pairs.append(match)
        pairs.sort(key=lambda item: item.score, reverse=True)
        return pairs


def heuristic_signals(issue: IssueSnapshot) -> dict[str, object]:
    body = issue.body.lower()
    text = f"{issue.title}\n{issue.body}"
    return {
        "age_days": issue.age_days,
        "comments": issue.comments,
        "has_repro": any(marker in body for marker in REPRO_MARKERS),
        "has_log": "```" in issue.body or "traceback" in body,
        "is_question": issue.title.strip().endswith("?")
        or body.lstrip().startswith(("how ", "why ", "what ", "is there", "can i")),
        "mentions_version": bool(re.search(r"\b0\.\d+\.\d+\b", text)),
        "bytes": len(issue.body),
    }


def label_taxonomy() -> str:
    return (
        "Labels (choose exactly one per axis):\n"
        "  category: bug | feature | docs | question | chore\n"
        "  severity: P0 (data loss, security, silent corruption) | "
        "P1 (core flow broken, no workaround) | "
        "P2 (degraded or workaround exists) | P3 (polish, docs, nice-to-have)\n"
        "  area: runtime | providers | tools | sessions-memory | config | brain | "
        "approvals | security | cli | docs | packaging | ui | other\n"
        "Rules: a report without reproduction steps is still triaged, but set "
        "needs_info=true. Only mark duplicate_of when a specific earlier issue "
        "covers the same root cause, not merely a similar title."
    )


LABEL_VALUES: frozenset[str] = frozenset(
    {
        # category axis
        "bug", "feature", "docs", "question", "chore",
        # severity axis
        "P0", "P1", "P2", "P3",
        # area axis
        "runtime", "providers", "tools", "sessions-memory", "config", "brain",
        "approvals", "security", "cli", "packaging", "ui", "other",
    }
)


def format_issue_brief(issue: IssueSnapshot, *, body_chars: int = 700) -> str:
    signals = heuristic_signals(issue)
    body = " ".join(issue.body.split())
    if len(body) > body_chars:
        body = body[:body_chars] + " ... [truncated; call get_issue]"
    labels = ", ".join(issue.labels) if issue.labels else "none"
    return (
        f"#{issue.number} — {issue.title}\n"
        f"  {issue.url} | by {issue.author} | open {signals['age_days']}d | "
        f"{issue.comments} comments | labels: {labels}\n"
        f"  signals: {signals}\n"
        f"  {body or '(empty)'}"
    )


def cluster_summary(pairs: Iterable[Similarity]) -> str:
    lines = [
        f"  #{item.number} ≈ {item.score:.2f}  shared: {', '.join(item.shared)}"
        for item in pairs
    ]
    return "\n".join(lines) if lines else "  (no pair above threshold)"
