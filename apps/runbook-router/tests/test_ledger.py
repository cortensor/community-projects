"""Local ledger: versions, active pointer, drift detection."""

from __future__ import annotations

from runbook_router.catalog import Document
from runbook_router.ledger import Ledger


def _doc(tmp_path, text="## Summary\n\nhello\n", skill_id="rb-x", name="rb-x"):
    path = tmp_path / f"{skill_id}.md"
    path.write_text(text, encoding="utf-8")
    document = Document(skill_id=skill_id, name=name, path=str(path), text=text)
    import hashlib

    document.sha256 = hashlib.sha256(text.encode()).hexdigest()
    return document


def test_record_and_read_back(tmp_path):
    document = _doc(tmp_path)
    with Ledger(tmp_path / "ledger.db") as ledger:
        ledger.record_ingest(document, "v1")
        row = ledger.active_version(document.skill_id)
    assert row is not None
    assert row.sdk_version == "v1"
    assert row.content_sha256 == document.sha256


def test_new_version_becomes_active_and_old_stays_verifiable(tmp_path):
    document = _doc(tmp_path)
    changed = _doc(tmp_path, text="## Summary\n\nhello again\n")
    with Ledger(tmp_path / "ledger.db") as ledger:
        ledger.record_ingest(document, "v1")
        ledger.record_ingest(changed, "v2")
        assert ledger.active_version(document.skill_id).sdk_version == "v2"
        stored = ledger.documents()
    assert ("rb-x", "v1") in stored
    assert ("rb-x", "v2") in stored
    assert stored[("rb-x", "*")].text == changed.text


def test_drift_detects_edit(tmp_path):
    document = _doc(tmp_path)
    with Ledger(tmp_path / "ledger.db") as ledger:
        ledger.record_ingest(document, "v1")
        drift = ledger.drift([document])
        assert drift and drift[0].changed is False
        edited = _doc(tmp_path, text="## Summary\n\nedited on disk\n")
        drift = ledger.drift([edited])
    assert drift[0].changed is True
    assert "changed on disk" in drift[0].describe()


def test_drift_for_unknown_runbook(tmp_path):
    document = _doc(tmp_path)
    with Ledger(tmp_path / "ledger.db") as ledger:
        drift = ledger.drift([document])
    assert drift[0].recorded_sha256 == ""
    assert drift[0].changed is True


def test_table_lists_active_versions(tmp_path):
    document = _doc(tmp_path)
    with Ledger(tmp_path / "ledger.db") as ledger:
        ledger.record_ingest(document, "v1")
        table = ledger.as_table()
    assert "rb-x" in table
    assert "v1" in table


def test_forget_removes_a_skill(tmp_path):
    document = _doc(tmp_path)
    with Ledger(tmp_path / "ledger.db") as ledger:
        ledger.record_ingest(document, "v1")
        ledger.forget(document.skill_id)
        assert ledger.active_version(document.skill_id) is None
