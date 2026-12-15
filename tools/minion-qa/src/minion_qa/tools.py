"""OpenMinion @tool definitions exposing MinionQA inspection primitives."""

from __future__ import annotations

import time
from typing import Any

from openminion import tool

from .checks import (
    compare_with_previous_qa_run,
    inspect_project_manifest,
    probe_provider_config,
    run_bounded_qa_checks,
    scan_secret_hygiene,
)


def _stamp(payload: dict[str, Any]) -> dict[str, Any]:
    out = dict(payload)
    out.setdefault("observed_at", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    return out


@tool(min_scope="READ_ONLY", idempotent=True)
def qa_inspect_manifest(target: str) -> dict[str, Any]:
    """Inspect repository layout, packaging, README, LICENSE, and Cortensor metadata."""
    return _stamp(inspect_project_manifest(target))


@tool(min_scope="READ_ONLY", idempotent=True)
def qa_scan_secrets(target: str) -> dict[str, Any]:
    """Scan a local project directory for accidental hardcoded secrets or tracked tokens."""
    return _stamp(scan_secret_hygiene(target))


@tool(min_scope="READ_ONLY", idempotent=True)
def qa_probe_provider(config_path: str = "") -> dict[str, Any]:
    """Check agents.json configuration and perform a zero-token provider reachability probe."""
    res = probe_provider_config(config_path or None)
    return _stamp(res.model_dump())


@tool(min_scope="READ_ONLY", idempotent=True)
def qa_compare_history(target: str) -> dict[str, Any]:
    """Fetch the most recent recorded QA verdict for this target to detect regressions."""
    return _stamp(compare_with_previous_qa_run(target))


# Intentionally uses default WRITE_SAFE scope (not READ_ONLY) so OpenMinion's ActionPolicy triggers interactive approval.
@tool(idempotent=True)
def qa_execute_tests(target: str) -> dict[str, Any]:
    """Run bounded Python syntax compilation and smoke/pytest verification for a local project."""
    return _stamp(run_bounded_qa_checks(target))
