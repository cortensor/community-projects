"""FastAPI Web Dashboard & CLI verification tests."""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from cortensor_poi_guard.cli import app as cli_app
from cortensor_poi_guard.config import PoiGuardConfig
from cortensor_poi_guard.web import create_app


def test_web_dashboard_and_rest_api_endpoints() -> None:
    logging.disable(logging.WARNING)
    tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    try:
        cfg = PoiGuardConfig(mode="demo", data_dir=Path(tmp.name))
        app = create_app(config=cfg, seed_demo_run=False)
        with TestClient(app) as client:
            home = client.get("/")
            assert home.status_code == 200
            assert "Cortensor Proof-of-Inference Guard" in home.text

            health = client.get("/api/health").json()
            assert health["ok"] is True
            assert health["mode"] == "demo"
            assert health["openminion_version"].startswith("0.1.")

            scenarios = client.get("/api/scenarios").json()
            assert len(scenarios) == 5
            assert any(s["id"] == "byzantine_drift" for s in scenarios)

            verify_resp = client.post(
                "/api/verify",
                json={"scenario": "byzantine_drift", "approve_promotion": True},
            )
            assert verify_resp.status_code == 200
            data = verify_resp.json()
            assert data["verdict"]["decision"] == "BLOCK_RELEASE"
            assert data["forensic_finding"]["severity"] == "critical"

            run_uuid = data["run_uuid"]
            fetched = client.get(f"/api/runs/{run_uuid}")
            assert fetched.status_code == 200
            assert fetched.json()["run_uuid"] == run_uuid

            missing = client.get("/api/runs/does-not-exist")
            assert missing.status_code == 404

            followup = client.post(
                "/api/followup",
                json={
                    "session_id": data["openminion_session_id"],
                    "question": "Follow-up: summarize last audit verdict.",
                },
            )
            assert followup.status_code == 200
            assert followup.json()["run_state"] == "completed"

            diag = client.get("/api/diagnostics").json()
            assert diag["runtime_mode"] == "brain"

            mem = client.get("/api/memory").json()
            assert mem["version"] == "memory_bundle.v1"
            assert len(mem["items"]) >= 1

            findings = client.get("/api/sdk-findings").json()
            assert len(findings) >= 7
    finally:
        tmp.cleanup()


def test_cli_scenarios_command() -> None:
    runner = CliRunner()
    result = runner.invoke(cli_app, ["scenarios"])
    assert result.exit_code == 0
    assert "healthy_quorum" in result.output
    assert "byzantine_drift" in result.output
