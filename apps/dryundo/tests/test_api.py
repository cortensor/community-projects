from pathlib import Path

from fastapi.testclient import TestClient

from dryundo.server import _Limiter, build_app
from dryundo.service import Service

REPLAY = {
    "mode": "replay",
    "provider": "echo",
    "model": None,
    "live_ready": False,
}


def _client(tmp_path: Path) -> TestClient:
    service = Service(tmp_path / "ws", echo=False, mode=dict(REPLAY))
    client = TestClient(build_app(service))
    client.headers.update({"X-DryUndo-Demo": "judge-demo-token"})
    return client


def test_health_fixtures_and_demo_round_trip(tmp_path: Path):
    client = _client(tmp_path)
    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["name"] == "DryUndo"
    assert body["mode"] == "replay"
    fixtures = client.get("/api/fixtures")
    assert fixtures.status_code == 200
    ids = [case["id"] for case in fixtures.json()["cases"]]
    assert "f02-drop-email" in ids
    assert "s16-broken-rollback" in ids

    created = client.post(
        "/api/projects",
        json={"rules": ["never drop a column that still has data"]},
    )
    assert created.status_code == 200
    project_id = created.json()["project_id"]
    dry = client.post(f"/api/projects/{project_id}/dry-run", json={"fixture_id": "f02-drop-email"})
    assert dry.status_code == 200
    report = dry.json()
    assert report["diff"]["rows_losing_data"] == 1204
    assert report["rollback"]["status"] == "MISMATCH"
    assert report["verdict"]["author"] == "replay"
    assert "copy_path" not in report

    pending = client.post(
        f"/api/projects/{project_id}/apply",
        json={"migration_id": report["migration_id"]},
    )
    assert pending.status_code == 200
    decided = client.post(
        f"/api/approvals/{pending.json()['approval_id']}",
        json={"decision": "deny"},
    )
    assert decided.status_code == 200
    assert decided.json()["file_unchanged"] is True
    receipts = client.get(f"/api/projects/{project_id}/receipts")
    assert receipts.status_code == 200
    assert receipts.json()["receipts"][0]["decision"] == "deny"


def test_custom_sql_reject_and_unknown_fixture(tmp_path: Path):
    client = _client(tmp_path)
    project_id = client.post("/api/projects", json={"rules": []}).json()["project_id"]
    rejected = client.post(
        f"/api/projects/{project_id}/dry-run",
        json={"up_sql": "ATTACH DATABASE 'x.db' AS x;"},
    )
    assert rejected.status_code == 400
    missing = client.post(
        f"/api/projects/{project_id}/dry-run",
        json={"fixture_id": "not-a-real-fixture"},
    )
    assert missing.status_code == 400
    page = client.get("/")
    assert page.status_code == 200
    assert "DryUndo" in page.text
    other = client.post(
        "/api/projects",
        json={"rules": []},
        headers={"X-DryUndo-Demo": "someone-else"},
    )
    assert other.status_code == 200
    leaked = client.post(
        f"/api/projects/{other.json()['project_id']}/dry-run",
        json={"fixture_id": "f01-add-column"},
    )
    assert leaked.status_code == 400
    vacuum = client.post(
        f"/api/projects/{project_id}/dry-run",
        json={"up_sql": "VACUUM INTO '/tmp/dryundo-escaped.db';"},
    )
    assert vacuum.status_code == 400
    assert "VACUUM" in vacuum.json()["error"]


def test_rate_limit_is_per_caller():
    limiter = _Limiter(per_caller=2, global_cap=10)
    assert limiter.allow("token:one") is True
    assert limiter.allow("token:one") is True
    assert limiter.allow("token:one") is False
    assert limiter.allow("token:two") is True


def test_wrong_demo_token_does_not_consume_an_approval(tmp_path: Path):
    client = _client(tmp_path)
    project_id = client.post("/api/projects", json={"rules": []}).json()["project_id"]
    report = client.post(
        f"/api/projects/{project_id}/dry-run",
        json={"fixture_id": "f01-add-column"},
    ).json()
    pending = client.post(
        f"/api/projects/{project_id}/apply",
        json={"migration_id": report["migration_id"]},
    )
    approval_id = pending.json()["approval_id"]
    stolen = client.post(
        f"/api/approvals/{approval_id}",
        json={"decision": "deny"},
        headers={"X-DryUndo-Demo": "someone-else"},
    )
    assert stolen.status_code == 400
    kept = client.post(
        f"/api/approvals/{approval_id}",
        json={"decision": "deny"},
    )
    assert kept.status_code == 200
    assert kept.json()["file_unchanged"] is True
