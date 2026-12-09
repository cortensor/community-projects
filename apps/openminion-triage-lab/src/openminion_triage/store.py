from __future__ import annotations

import json
from pathlib import Path

from .models import Issue


class IssueStore:
    def __init__(self, issues: list[Issue]) -> None:
        self._issues = {issue.id: issue for issue in issues}

    @classmethod
    def from_file(cls, path: str | Path) -> IssueStore:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        raw_issues = payload.get("issues", payload) if isinstance(payload, dict) else payload
        issues = [Issue.model_validate(raw) for raw in raw_issues]
        return cls(issues)

    def get(self, issue_id: str) -> Issue | None:
        return self._issues.get(issue_id)

    def require(self, issue_id: str) -> Issue:
        issue = self.get(issue_id)
        if issue is None:
            raise KeyError(f"unknown issue {issue_id}")
        return issue

    def list(self) -> list[Issue]:
        return [self._issues[key] for key in sorted(self._issues)]

    def stats(self) -> dict[str, object]:
        labels: dict[str, int] = {}
        languages: dict[str, int] = {}
        for issue in self._issues.values():
            for label in issue.labels:
                labels[label] = labels.get(label, 0) + 1
            language = issue.language or "unknown"
            languages[language] = languages.get(language, 0) + 1
        return {
            "issues": len(self._issues),
            "labels": dict(sorted(labels.items())),
            "languages": dict(sorted(languages.items())),
        }
