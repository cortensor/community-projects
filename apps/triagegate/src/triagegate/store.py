import json
from pathlib import Path
from threading import Lock

from pydantic import TypeAdapter

from .models import Issue


def load_issues(path) -> list[Issue]:
    return TypeAdapter(list[Issue]).validate_json(Path(path).read_bytes())


class IssueStore:
    def __init__(self, issues: list[Issue]):
        self._issues = {issue.id: issue for issue in issues}
        self._labels: dict[str, set[str]] = {issue_id: set() for issue_id in self._issues}
        self._closed: set[str] = set()
        self._lock = Lock()
        self.executed: list[tuple] = []

    def list_issues(self) -> list[dict]:
        return [
            {"id": issue_id, "title": self._issues[issue_id].title}
            for issue_id in sorted(self._issues)
        ]

    def get(self, issue_id) -> Issue:
        return self._issues[issue_id]

    def add_labels(self, issue_id, labels: list[str]) -> None:
        with self._lock:
            self.executed.append(("apply_labels", issue_id, tuple(labels)))
            self._labels[issue_id].update(labels)

    def close(self, issue_id) -> None:
        with self._lock:
            self.executed.append(("close_issue", issue_id))
            self.get(issue_id)
            self._closed.add(issue_id)

    def state(self) -> dict:
        with self._lock:
            return {
                issue_id: {"labels": sorted(labels), "closed": issue_id in self._closed}
                for issue_id, labels in self._labels.items()
            }

    def write_state(self, path) -> None:
        Path(path).write_text(
            json.dumps(self.state(), sort_keys=True, indent=2) + "\n", encoding="utf-8"
        )
