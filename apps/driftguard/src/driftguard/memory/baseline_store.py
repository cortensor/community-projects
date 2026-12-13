"""OpenMinion MemoryBundle wrapper for baseline claims and user-approved waivers."""

from __future__ import annotations

from pathlib import Path

from openminion.modules.memory.portability import (
    MemoryBundle,
    export_bundle,
    import_bundle,
    load_bundle,
    save_bundle,
)
from pydantic import BaseModel, ValidationError


class BaselineEntry(BaseModel):
    """Single claim verification snapshot persisted across DriftGuard runs."""

    claim_id: str
    status: str
    source_file: str
    raw_text: str
    waived_reason: str = ""


class BaselineMemoryStore:
    """Persist and reload DriftGuard baselines via OpenMinion MemoryBundle."""

    def __init__(self, bundle_path: str | Path) -> None:
        self.bundle_path = Path(bundle_path)

    def save_entries(self, entries: list[BaselineEntry], repo_name: str) -> MemoryBundle:
        """Export baseline entries into a portable MemoryBundle and save to disk."""
        items = [entry.model_dump(mode="json") for entry in entries]
        bundle = export_bundle(
            items,
            metadata={"repo_name": repo_name, "tool": "driftguard"},
        )
        self.bundle_path.parent.mkdir(parents=True, exist_ok=True)
        save_bundle(bundle, self.bundle_path)
        return bundle

    def load_entries(self) -> list[BaselineEntry]:
        """Load baseline entries using OpenMinion load_bundle + import_bundle."""
        if not self.bundle_path.is_file():
            return []
        bundle = load_bundle(self.bundle_path)
        import_bundle(bundle, trust_mode="direct")
        entries: list[BaselineEntry] = []
        for raw_item in bundle.items:
            try:
                entries.append(BaselineEntry.model_validate(raw_item))
            except ValidationError:
                continue
        return entries

    def waived_claim_ids(self) -> set[str]:
        """Return claim IDs explicitly marked as waived in baseline memory."""
        return {entry.claim_id for entry in self.load_entries() if entry.status == "waived"}
