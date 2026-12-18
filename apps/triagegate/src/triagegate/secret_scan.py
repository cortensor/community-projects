import json
import re
from pathlib import Path

from .models import Issue, IssueTriage, ModelTriage, SecretHit


def load_patterns(path) -> list[tuple[str, re.Pattern]]:
    entries = json.loads(Path(path).read_text(encoding="utf-8"))
    return [(entry["pattern_id"], re.compile(entry["regex"])) for entry in entries]


def scan(issue: Issue, patterns) -> list[SecretHit]:
    hits = []
    for field in ("title", "body"):
        seen = set()
        for pattern_id, pattern in patterns:
            if pattern_id not in seen and pattern.search(getattr(issue, field)):
                hits.append(SecretHit(pattern_id=pattern_id, field=field))
                seen.add(pattern_id)
    return hits


def redact(text: str, patterns) -> str:
    matches = [
        (match.start(), match.end(), pattern_id)
        for pattern_id, pattern in patterns
        for match in pattern.finditer(text)
    ]
    spans = []
    for start, end, pattern_id in sorted(matches, key=lambda match: match[0]):
        if spans and start < spans[-1][1]:
            previous_start, previous_end, previous_id = spans[-1]
            spans[-1] = (previous_start, max(previous_end, end), previous_id)
        else:
            spans.append((start, end, pattern_id))

    parts = []
    cursor = 0
    for start, end, pattern_id in spans:
        parts.extend((text[cursor:start], f"[REDACTED:{pattern_id}]"))
        cursor = end
    parts.append(text[cursor:])
    return "".join(parts)


def redact_issue(issue: Issue, patterns) -> Issue:
    return issue.model_copy(update={
        "title": redact(issue.title, patterns),
        "body": redact(issue.body, patterns),
    })


def merge(model: ModelTriage, hits: list[SecretHit]) -> IssueTriage:
    return IssueTriage(
        issue_id=model.issue_id,
        category="security" if hits else model.category,
        labels=model.labels,
        duplicate_of=model.duplicate_of,
        private_security=model.private_security or bool(hits),
        secret_pattern_hits=hits,
        model_category=model.category,
        rationale=model.rationale,
    )


def merge_failed(issue_id: str, hits) -> IssueTriage:
    return IssueTriage(
        issue_id=issue_id,
        labels=["needs-triage"],
        private_security=bool(hits),
        secret_pattern_hits=hits,
    )
