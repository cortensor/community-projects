import json
from pathlib import Path
from fastapi.testclient import TestClient

from dryundo.engine import dry_run, test_rollback as run_rollback_check
from dryundo.server import build_app
from dryundo.service import Service

ROOT = Path(__file__).resolve().parents[1]


def test_cortensor_fixture_catches_40_rows_and_mismatch(tmp_path):
    db = ROOT / "fixtures" / "cortensor.db"
    assert db.is_file()
    up_sql = (ROOT / "fixtures" / "suite" / "c01-drop-session-state" / "up.sql").read_text(encoding="utf-8")
    down_sql = (ROOT / "fixtures" / "suite" / "c01-drop-session-state" / "down.sql").read_text(encoding="utf-8")
    dr = dry_run(db, up_sql, tmp_path / "dry")
    rb = run_rollback_check(db, up_sql, down_sql, tmp_path / "rb")
    assert dr["ok"] is True
    assert dr["diff"]["rows_losing_data"] == 40
    assert rb["status"] == "MISMATCH"
    assert rb["match"] is False


def test_committed_live_receipt_is_real_groq_turn_and_served_by_api(tmp_path):
    receipt_path = ROOT / "runs" / "live" / "receipt.json"
    assert receipt_path.is_file()
    data = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert data["mode"] == "live"
    assert data["provider"] == "groq"
    assert data["model"] == "openai/gpt-oss-20b"
    assert data["outcomes"]["deny"]["file_unchanged"] is True
    assert data["outcomes"]["deny"]["approval_events"][0]["decision"] == "deny"
    assert data["outcomes"]["approve"]["file_unchanged"] is False
    assert data["outcomes"]["approve"]["approval_events"][0]["decision"] == "approve"

    app = build_app(Service(tmp_path, echo=False))
    client = TestClient(app)
    resp = client.get("/api/runs/live")
    assert resp.status_code == 200
    body = resp.json()
    assert body["available"] is True
    assert body["receipt"]["provider"] == "groq"


def test_building_blocks_and_findings_repro_scripts_exist():
    assert (ROOT / "BUILDING_BLOCKS.md").is_file()
    assert (ROOT / "docs" / "WHAT_WE_LEARNED.md").is_file()
    assert (ROOT / "docs" / "DEMO.md").is_file()
    assert (ROOT / ".github" / "workflows" / "ci.yml").is_file()
    repros = sorted((ROOT / "findings").glob("*.py"))
    assert len(repros) == 7
