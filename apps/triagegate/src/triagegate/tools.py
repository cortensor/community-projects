import json
import re

from openminion import tool

from .models import Issue
from .store import IssueStore

_WORD = re.compile(r"\w+")


def _words(issue: Issue) -> set[str]:
    return set(_WORD.findall(f"{issue.title} {issue.body}".lower()))


def make_tools(store: IssueStore) -> tuple[list, list]:
    @tool(min_scope="READ_ONLY", idempotent=True)
    def list_issues() -> list[dict]:
        """List issue IDs and titles."""
        return store.list_issues()

    @tool(min_scope="READ_ONLY", idempotent=True)
    def read_issue(issue_id: str) -> str:
        """Read an issue by ID."""
        issue = store.get(issue_id)
        return f"{issue.id}: {issue.title}\n\n{issue.body}"

    @tool(min_scope="READ_ONLY", idempotent=True)
    def find_similar(issue_id: str) -> str:
        """Find up to two other issues ranked by word overlap."""
        source_words = _words(store.get(issue_id))
        candidates = []
        for entry in store.list_issues():
            candidate_id = entry["id"]
            if candidate_id == issue_id:
                continue
            candidate_words = _words(store.get(candidate_id))
            union = source_words | candidate_words
            score = len(source_words & candidate_words) / len(union) if union else 0.0
            candidates.append({**entry, "score": score})
        candidates.sort(key=lambda entry: (-entry["score"], entry["id"]))
        return json.dumps([
            {**entry, "score": round(entry["score"], 2)} for entry in candidates[:2]
        ])

    @tool
    def apply_labels(issue_id: str, labels: list[str]) -> str:
        """Add labels to an issue."""
        store.add_labels(issue_id, labels)
        return f"Applied labels to {issue_id}."

    @tool(dangerous=True)
    def close_issue(issue_id: str) -> str:
        """Close an issue."""
        store.close(issue_id)
        return f"Closed {issue_id}."

    return [list_issues, read_issue, find_similar], [apply_labels, close_issue]
