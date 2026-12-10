from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any, cast

from openminion import tool as openminion_tool

from .observations import ObservationLog
from .store import IssueStore

ToolInput = str | Callable[..., Any]

EXCERPT_LENGTH = 240


def tool(**kwargs: Any) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    decorator = openminion_tool(**kwargs)
    return cast(Callable[[Callable[..., Any]], Callable[..., Any]], decorator)


def _excerpt(payload: str) -> str:
    return payload if len(payload) <= EXCERPT_LENGTH else payload[:EXCERPT_LENGTH] + "..."


def build_tools(store: IssueStore, log: ObservationLog | None = None) -> list[ToolInput]:
    @tool(
        name="read_issue",
        description="Read one issue record by id, including its labels and signals.",
        min_scope="READ_ONLY",
        idempotent=True,
        tags=("triage", "read"),
    )
    def read_issue(issue_id: str) -> str:
        issue = store.get(issue_id)
        if issue is None:
            payload = json.dumps({"error": f"unknown issue {issue_id}"})
            if log is not None:
                log.record(
                    "read_issue",
                    {"issue_id": issue_id},
                    {"error": f"unknown issue {issue_id}"},
                    _excerpt(payload),
                )
            return payload
        facts = {
            "id": issue.id,
            "title": issue.title,
            "body": issue.body,
            "labels": list(issue.labels),
            "language": issue.language,
            "signals": dict(issue.signals),
        }
        payload = json.dumps(issue.model_dump(mode="json"))
        if log is not None:
            log.record("read_issue", {"issue_id": issue_id}, facts, _excerpt(payload))
        return payload

    @tool(
        name="list_issues",
        description="List the issue ids available for triage, newest label order preserved.",
        min_scope="READ_ONLY",
        idempotent=True,
        tags=("triage", "read"),
    )
    def list_issues(limit: int = 20) -> str:
        selected = store.list()[: max(limit, 0)]
        facts = {
            "count": len(selected),
            "ids": [issue.id for issue in selected],
            "titles": [issue.title for issue in selected],
        }
        payload = json.dumps(
            [
                {"id": issue.id, "title": issue.title, "labels": issue.labels}
                for issue in selected
            ]
        )
        if log is not None:
            log.record("list_issues", {"limit": limit}, facts, _excerpt(payload))
        return payload

    @tool(
        name="issue_stats",
        description="Summarize the issue corpus: count, label histogram and language histogram.",
        min_scope="READ_ONLY",
        idempotent=True,
        tags=("triage", "read"),
    )
    def issue_stats() -> str:
        stats = store.stats()
        facts = {
            "issues": stats.get("issues"),
            "labels": stats.get("labels"),
            "languages": stats.get("languages"),
        }
        payload = json.dumps(stats)
        if log is not None:
            log.record("issue_stats", {}, facts, _excerpt(payload))
        return payload

    return [read_issue, list_issues, issue_stats]


def tool_names(tools: list[ToolInput]) -> list[str]:
    names: list[str] = []
    for entry in tools:
        declaration = getattr(entry, "tool_decl", None)
        name = getattr(declaration, "name", None)
        names.append(name if isinstance(name, str) else getattr(entry, "__name__", "tool"))
    return names


def tool_scopes(tools: list[ToolInput]) -> dict[str, str]:
    scopes: dict[str, str] = {}
    for entry in tools:
        declaration = getattr(entry, "tool_decl", None)
        name = getattr(declaration, "name", None)
        scope = getattr(declaration, "min_scope", None)
        if isinstance(name, str):
            scopes[name] = scope if isinstance(scope, str) else "UNKNOWN"
    return scopes


def tool_idempotency(tools: list[ToolInput]) -> dict[str, bool]:
    flags: dict[str, bool] = {}
    for entry in tools:
        declaration = getattr(entry, "tool_decl", None)
        name = getattr(declaration, "name", None)
        idempotent = getattr(declaration, "idempotent", None)
        if isinstance(name, str):
            flags[name] = bool(idempotent)
    return flags


def tool_declarations(tools: list[ToolInput]) -> list[Any]:
    declarations: list[Any] = []
    for entry in tools:
        declaration = getattr(entry, "tool_decl", None)
        if declaration is not None:
            declarations.append(declaration)
    return declarations
