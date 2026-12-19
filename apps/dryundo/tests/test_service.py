from pathlib import Path

from dryundo.engine import checksum, file_sha256
from dryundo.service import Service

REPLAY = {
    "mode": "replay",
    "provider": "echo",
    "runtime_provider": "echo",
    "model": None,
    "live_ready": False,
    "key_env": None,
}
RULE = "never drop a column that still has data"


def _service(tmp_path: Path) -> Service:
    return Service(tmp_path / "ws", echo=False, mode=dict(REPLAY))


def test_deny_leaves_the_real_file_byte_for_byte(tmp_path: Path):
    service = _service(tmp_path)
    project = service.create_project([RULE])
    report = service.run_dry(project["project_id"], fixture_id="f02-drop-email", up_sql=None, down_sql=None)
    real = Path(service.ledger.get_project(project["project_id"])["db_path"])
    before = file_sha256(real)
    logical = checksum(real)["overall"]
    pending = service.request_apply(project["project_id"], report["migration_id"])
    decided = service.resolve(pending["approval_id"], "deny")
    assert decided["decision"] == "deny"
    assert decided["file_unchanged"] is True
    assert decided["logical_unchanged"] is True
    assert file_sha256(real) == before
    assert checksum(real)["overall"] == logical
    receipt = decided["receipt"]
    assert receipt["decision"] == "denied" or receipt["decision"] == "deny"
    assert receipt["session_id"] == project["session_id"]
    assert receipt["run_id"]
    assert receipt["thread_id"]
    assert receipt["approval_id"] == pending["approval_id"]
    assert receipt["openminion_ids"] is False
    assert receipt["file_sha256_before"] == receipt["file_sha256_after"] == before


def test_approve_applies_and_records_a_receipt(tmp_path: Path):
    service = _service(tmp_path)
    project = service.create_project([])
    report = service.run_dry(project["project_id"], fixture_id="f01-add-column", up_sql=None, down_sql=None)
    assert report["verdict"]["verdict"] == "safe"
    assert report["rollback"]["status"] == "MATCH"
    real = Path(service.ledger.get_project(project["project_id"])["db_path"])
    before = file_sha256(real)
    pending = service.request_apply(project["project_id"], report["migration_id"])
    decided = service.resolve(pending["approval_id"], "approve")
    assert decided["decision"] == "approve"
    assert decided["file_unchanged"] is False
    assert file_sha256(real) != before
    assert decided["logical_sha256_before"] != decided["logical_sha256_after"]
    receipt = decided["receipt"]
    assert receipt["session_id"]
    assert receipt["run_id"].startswith("replay-")
    assert receipt["thread_id"]
    assert "nickname" in _columns(real, "customers")


def test_session_rule_is_cited_on_the_follow_up(tmp_path: Path):
    service = _service(tmp_path)
    project = service.create_project([RULE])
    first = service.run_dry(project["project_id"], fixture_id="f02-drop-email", up_sql=None, down_sql=None)
    second = service.run_dry(project["project_id"], fixture_id="f07-drop-note-body", up_sql=None, down_sql=None)
    assert first["session_id"] == second["session_id"] == project["session_id"]
    assert RULE in first["verdict"]["cited_rules"]
    assert "customers.email" in first["verdict"]["summary"]
    assert RULE in second["verdict"]["cited_rules"]
    assert "notes.body" in second["verdict"]["summary"]
    assert second["verdict"]["verdict"] == "destructive"
    assert second["verdict"]["author"] == "replay"


def test_failed_up_migration_cannot_be_applied(tmp_path: Path):
    service = _service(tmp_path)
    project = service.create_project([])
    report = service.run_dry(project["project_id"], fixture_id="s18-up-fails", up_sql=None, down_sql=None)
    assert report["verdict"]["verdict"] == "failed"
    try:
        service.request_apply(project["project_id"], report["migration_id"])
    except Exception as exc:
        assert "failed" in str(exc).lower()
    else:
        raise AssertionError("apply should have been rejected")


def test_project_quota_stops_a_session_from_growing_without_a_bound(tmp_path: Path):
    service = _service(tmp_path)
    service.max_projects_per_token = 1
    service.create_project([])
    try:
        service.create_project([])
    except Exception as exc:
        assert "maximum number of projects" in str(exc)
    else:
        raise AssertionError("second project should have been refused")


def test_dry_run_does_not_keep_the_copy(tmp_path: Path):
    service = _service(tmp_path)
    project = service.create_project([])
    service.run_dry(project["project_id"], fixture_id="f01-add-column", up_sql=None, down_sql=None)
    work = service.workspace / "projects" / project["project_id"] / "work"
    leftover = list(work.rglob("*.db")) if work.exists() else []
    assert leftover == []


def _columns(path: Path, table: str) -> list[str]:
    import sqlite3

    conn = sqlite3.connect(path)
    try:
        rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    finally:
        conn.close()
    return [row[1] for row in rows]
