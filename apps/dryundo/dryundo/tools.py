"""OpenMinion tools. They take ids, never filesystem paths or raw SQL."""

from __future__ import annotations

from contextvars import ContextVar
from typing import Any

from openminion import tool

services_var: ContextVar[Any] = ContextVar("dryundo_services")


def bind_services(services: Any):
    return services_var.set(services)


def reset_services(token) -> None:
    services_var.reset(token)


def _services():
    try:
        return services_var.get()
    except LookupError as exc:
        raise RuntimeError("DryUndo tools are not bound to a workspace") from exc


@tool(min_scope="READ_ONLY", idempotent=True)
def inspect_schema(project_id: str) -> dict:
    """List tables and checksums for a DryUndo project. Read-only."""

    return _services().tool_inspect_schema(project_id)


@tool(min_scope="READ_ONLY", idempotent=True)
def dry_run_on_copy(project_id: str, migration_id: str) -> dict:
    """Return the stored dry-run summary for one migration. Read-only."""

    return _services().tool_dry_run(project_id, migration_id)


@tool(min_scope="READ_ONLY", idempotent=True)
def diff_rows(project_id: str, migration_id: str) -> dict:
    """Return row-loss counts for one migration. Read-only."""

    return _services().tool_diff(project_id, migration_id)


@tool(min_scope="READ_ONLY", idempotent=True)
def test_rollback(project_id: str, migration_id: str, down_sql: str) -> dict:
    """Run up then down on a fresh copy and compare checksums. Read-only on the real file."""

    return _services().tool_test_rollback(project_id, migration_id, down_sql)


@tool(dangerous=True)
def apply_migration(project_id: str, migration_id: str) -> dict:
    """Apply a reviewed migration to the real SQLite file. Requires approval."""

    return _services().tool_apply(project_id, migration_id)


READ_TOOLS = [inspect_schema, dry_run_on_copy, diff_rows, test_rollback]
WRITE_TOOLS = [apply_migration]
ALL_TOOLS = READ_TOOLS + WRITE_TOOLS
