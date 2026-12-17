"""Portable cross-session memory persistence built on openminion.MemoryBundle."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openminion import MemoryBundle

from minion_sentinel.models import AuditReport


def default_memory_path(state_dir: Path) -> Path:
    return state_dir / "sentinel_memory_bundle.json"


def _load_bundle_or_empty(bundle_path: Path) -> MemoryBundle:
    if not bundle_path.exists():
        return MemoryBundle()
    return MemoryBundle.from_json(bundle_path.read_text(encoding="utf-8"))


def load_prior_repo_findings(bundle_path: Path, repo_name: str) -> list[dict[str, Any]]:
    """Recall previously recorded findings for repo_name from a MemoryBundle."""
    bundle = _load_bundle_or_empty(bundle_path)
    return [
        item
        for item in bundle.items
        if item.get("repo_name") == repo_name
    ]


def record_audit_memory(
    bundle_path: Path,
    report: AuditReport,
    *,
    session_id: str,
) -> MemoryBundle:
    """Persist distilled audit verdict and findings into a portable MemoryBundle."""
    existing_items = list(_load_bundle_or_empty(bundle_path).items)

    entry = {
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "session_id": session_id,
        "repo_name": report.repo_name,
        "verdict": report.verdict,
        "summary": report.summary,
        "finding_summaries": [
            f"[{f.severity}] {f.file_path}: {f.summary}" for f in report.findings
        ],
    }
    updated_items = [*existing_items[-19:], entry]
    bundle = MemoryBundle(
        items=updated_items,
        metadata={
            "owner": "minion-sentinel",
            "last_session_id": session_id,
            "last_repo": report.repo_name,
        },
    )
    bundle_path.parent.mkdir(parents=True, exist_ok=True)
    bundle_path.write_text(bundle.to_json(), encoding="utf-8")
    return bundle
