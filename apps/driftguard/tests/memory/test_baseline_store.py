"""Tests for OpenMinion MemoryBundle baseline persistence and waivers."""

from pathlib import Path

from driftguard.memory.baseline_store import BaselineEntry, BaselineMemoryStore


def test_memory_bundle_roundtrip_and_waived_ids(tmp_path: Path) -> None:
    store = BaselineMemoryStore(tmp_path / "baseline_memory_bundle.json")
    assert store.load_entries() == []

    entries = [
        BaselineEntry(
            claim_id="abc123",
            status="verified",
            source_file="docs/quickstart.md",
            raw_text="samplecli inspect --name demo",
        ),
        BaselineEntry(
            claim_id="waive999",
            status="waived",
            source_file="docs/quickstart.md",
            raw_text="docs/legacy-guide.md",
            waived_reason="Known archive link",
        ),
    ]
    bundle = store.save_entries(entries, repo_name="sample_drifted_repo")
    assert bundle.metadata["repo_name"] == "sample_drifted_repo"

    loaded = store.load_entries()
    assert len(loaded) == 2
    assert store.waived_claim_ids() == {"waive999"}
