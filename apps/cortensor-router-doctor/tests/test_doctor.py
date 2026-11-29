"""Unit tests for cortensor-router-doctor tools, schemas, and policy boundaries."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cortensor_router_doctor.models import DiagnosticFinding, IncidentReport
from cortensor_router_doctor.tools import (
    audit_config_data,
    audit_openminion_config,
    inspect_runtime_environment,
    parse_router_log_text,
    parse_router_logs,
    write_remediation_runbook,
)

APP_ROOT = Path(__file__).resolve().parent.parent


def test_audit_detects_all_cortensor_misconfigurations() -> None:
    sample = json.loads((APP_ROOT / "samples" / "broken-cortensor-agents.json").read_text(encoding="utf-8"))
    report = audit_config_data(sample)
    codes = {f["code"] for f in report["findings"]}

    assert "INLINE_PROVIDER_SECRET" in codes
    assert "CORTENSOR_BASE_URL_PATH" in codes
    assert "CORTENSOR_TIMEOUT_UNDER_PRECOMMIT" in codes
    assert "CORTENSOR_LOW_WAIT_ATTEMPTS" in codes
    assert "CORTENSOR_EMPTY_DEDICATED_POOL" in codes
    assert "UNSUPPORTED_AGENT_PERMISSION_MODE" in codes
    assert "GATEWAY_TIMEOUT_TOO_SHORT_FOR_CORTENSOR" in codes
    assert report["finding_count"] == 7


def test_audit_passes_clean_cortensor_config() -> None:
    clean = {
        "default_agent": "prod-router",
        "gateway": {"api_turn_timeout_seconds": 360},
        "agents": {"prod-router": {"provider": "cortensor"}},
        "providers": {
            "cortensor": {
                "api_key": "",
                "api_key_env": "CORTENSOR_API_KEY",
                "base_url": "http://127.0.0.1:8080/api/v2/completions",
                "precommit_timeout_seconds": 300,
                "transport_timeout_buffer_seconds": 30,
                "timeout_seconds": 420,
                "result_wait_attempts": 3,
                "session_pool": "auto",
                "dedicated_session_ids": [],
                "ephemeral_session_ids": [],
            }
        },
    }
    report = audit_config_data(clean)
    assert report["finding_count"] == 0
    assert report["default_provider"] == "cortensor"


def test_parse_router_log_text_counts_incidents_and_percentiles() -> None:
    text = (APP_ROOT / "samples" / "router-incident.log").read_text(encoding="utf-8")
    parsed = parse_router_log_text(text)

    assert parsed["total_lines"] == 9
    assert parsed["counts"]["precommit_timeout"] == 2
    assert parsed["counts"]["session_pool_exhausted"] == 1
    assert parsed["counts"]["http_5xx"] == 1
    assert parsed["counts"]["auth_error"] == 1
    assert parsed["counts"]["tool_policy_denied"] == 1
    assert parsed["counts"]["ok_completions"] == 3
    assert parsed["total_errors"] == 5
    assert parsed["latency_ms"]["p50"] == 1890.0
    assert parsed["latency_ms"]["p95"] >= 120000.0


def test_tool_wrappers_return_valid_json() -> None:
    cfg_raw = audit_openminion_config(str(APP_ROOT / "samples" / "broken-cortensor-agents.json"))
    cfg = json.loads(cfg_raw)
    assert cfg["finding_count"] == 7

    log_raw = parse_router_logs(str(APP_ROOT / "samples" / "router-incident.log"))
    logs = json.loads(log_raw)
    assert logs["total_errors"] == 5

    env_raw = inspect_runtime_environment(str(APP_ROOT))
    env = json.loads(env_raw)
    assert "os" in env and "platform_caveat" in env


def test_write_runbook_enforces_workspace_boundary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "runs" / "ok.md"
    res = json.loads(write_remediation_runbook(str(out), "# Runbook\n- Fix timeout"))
    assert res["written"] is True
    assert out.exists()

    outside = tmp_path.parent / "escape.md"
    with pytest.raises(ValueError, match="escapes allowed root"):
        write_remediation_runbook(str(outside), "# Nope")


def test_incident_report_pydantic_schema() -> None:
    rep = IncidentReport(
        overall_status="critical",
        summary="Inline secret and precommit timeouts detected.",
        findings=[
            DiagnosticFinding(
                code="INLINE_PROVIDER_SECRET",
                severity="critical",
                component="providers.cortensor",
                summary="Hardcoded api_key in agents.json.",
                recommendation="Move secret to CORTENSOR_API_KEY env var.",
            )
        ],
        immediate_actions=["Rotate key", "Raise timeout_seconds to 420"],
        confidence=0.95,
    )
    dumped = json.loads(rep.model_dump_json())
    assert dumped["overall_status"] == "critical"
    assert len(dumped["findings"]) == 1
