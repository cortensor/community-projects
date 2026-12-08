"""Portable Incident Runbook Memory backed by OpenMinion's MemoryBundle."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from openminion import MemoryBundle
from openminion.modules.memory.portability import (
    export_bundle,
    import_bundle,
    load_bundle,
    save_bundle,
)

from cordoctor.models import DoctorReport


class IncidentRunbookStore:
    """Persists resolved diagnostic incidents as portable OpenMinion MemoryBundles."""

    def __init__(self, bundle_path: str | Path) -> None:
        self.bundle_path = Path(bundle_path).expanduser().resolve()

    def load(self) -> MemoryBundle:
        if not self.bundle_path.is_file():
            return export_bundle(
                items=[],
                metadata={
                    "application": "cordoctor",
                    "schema": "incident_runbook.v1",
                },
            )
        bundle = load_bundle(self.bundle_path)
        # Validate bundle contract via OpenMinion's import_bundle helper
        import_bundle(bundle, trust_mode="direct")
        return bundle

    def find_matching_runbook(self, issue_codes: set[str]) -> dict[str, Any] | None:
        """Match current symptom codes against previously resolved incidents."""
        if not issue_codes:
            return None
        bundle = self.load()
        best_match: dict[str, Any] | None = None
        best_overlap = 0
        for item in bundle.items:
            past_codes = set(item.get("issue_codes") or [])
            overlap = len(issue_codes & past_codes)
            if overlap > best_overlap:
                best_overlap = overlap
                best_match = item
        return best_match

    def record_resolution(
        self,
        *,
        report: DoctorReport,
        applied_fixes: list[str],
        verified: bool,
        session_id: str,
    ) -> str:
        """Append a newly resolved incident to the MemoryBundle snapshot on disk."""
        bundle = self.load()
        runbook_id = f"rb-{uuid4().hex[:8]}"
        entry: dict[str, Any] = {
            "runbook_id": runbook_id,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "incident_title": report.incident_title,
            "issue_codes": sorted({f.code for f in report.findings}),
            "recommended_fix_codes": list(report.recommended_fix_codes),
            "applied_fixes": list(applied_fixes),
            "verified": verified,
            "session_id": session_id,
        }
        updated = export_bundle(
            items=[*bundle.items, entry],
            metadata={
                **bundle.metadata,
                "application": "cordoctor",
                "last_updated": entry["recorded_at"],
                "total_runbooks": len(bundle.items) + 1,
            },
        )
        self.bundle_path.parent.mkdir(parents=True, exist_ok=True)
        save_bundle(updated, self.bundle_path)
        return runbook_id
