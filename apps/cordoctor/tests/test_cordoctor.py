"""Unit, OpenMinion 0.1.25 SDK contract, plugin, PoI simulator, and live integration tests for CorDoctor."""

from __future__ import annotations

import json
import os
from pathlib import Path

import openminion
import pytest
from openminion import APIRuntime
from openminion.modules.storage.runtime.sqlite import resolve_database_path
from openminion.services.runtime.plugins.discovery import (
    discover_plugin_manifests,
    load_plugin_module,
)

from cordoctor.cli import main as cli_main
from cordoctor.engine import CorDoctorEngine, build_doctor_runtime_config
from cordoctor.memory_store import IncidentRunbookStore
from cordoctor.models import DiagnosticFinding, DoctorReport
from cordoctor.router_sim import CortensorRouterSimulator
from cordoctor.scenarios import SCENARIOS, materialize_scenario
from cordoctor.tools import (
    READ_ONLY_DIAGNOSTIC_TOOLS,
    REMEDIATION_TOOLS,
    analyze_workspace_config,
    apply_workspace_remediation,
    canonical_sha256_digest,
    inspect_env_and_gitignore,
    probe_cortensor_poi_sla_sync,
    redact_secrets,
    scan_runtime_logs,
)
from cordoctor.workbench import build_workbench_html

REPO_ROOT = Path(__file__).resolve().parents[1]
PLUGINS_DIR = REPO_ROOT / "plugins"


def test_secret_redaction_masks_all_credential_patterns() -> None:
    raw = (
        "Authorization: Bearer super_secret_token_99999 and "
        "api_key=sk-abc1234567890def and cor_livekey987654321"
    )
    sanitized = redact_secrets(raw)
    assert "super_secret_token" not in sanitized
    assert "sk-abc1234567890def" not in sanitized
    assert "cor_livekey987654321" not in sanitized
    assert sanitized.count("[REDACTED_SECRET]") == 3


def test_openminion_tool_permission_contracts() -> None:
    assert len(READ_ONLY_DIAGNOSTIC_TOOLS) >= 6
    for ro_tool in READ_ONLY_DIAGNOSTIC_TOOLS:
        decl = getattr(ro_tool, "tool_decl")
        assert decl.min_scope == "READ_ONLY"
        assert decl.idempotent is True
        assert decl.dangerous is False

    for write_tool in REMEDIATION_TOOLS:
        decl = getattr(write_tool, "tool_decl")
        assert decl.min_scope == "WRITE_SAFE"
        assert decl.dangerous is True


@pytest.mark.parametrize("scenario_name", sorted(SCENARIOS.keys()))
def test_scenarios_detect_and_remediate_cleanly(
    scenario_name: str, tmp_path: Path
) -> None:
    ws = materialize_scenario(scenario_name, tmp_path / scenario_name)

    before = analyze_workspace_config(str(ws))
    assert before["status"] == "ok"
    assert before["issue_count"] >= 1

    env_audit = json.loads(inspect_env_and_gitignore(str(ws)))
    logs_audit = json.loads(scan_runtime_logs(str(ws)))
    assert logs_audit["match_count"] >= 2

    fix_codes = [item["remediation_code"] for item in before["detected_issues"]]
    for item in env_audit["detected_issues"]:
        fix_codes.append(item["remediation_code"])

    rem_result = json.loads(
        apply_workspace_remediation(str(ws), ",".join(dict.fromkeys(fix_codes)))
    )
    assert rem_result["ok"] is True
    assert (ws / "agents.json.bak").is_file()

    after = analyze_workspace_config(str(ws))
    assert after["issue_count"] == 0, f"Remaining issues: {after['detected_issues']}"

    after_env = json.loads(inspect_env_and_gitignore(str(ws)))
    assert after_env["detected_issues"] == []


def test_memory_bundle_runbook_roundtrip_and_matching(tmp_path: Path) -> None:
    store = IncidentRunbookStore(tmp_path / "incident_memory_bundle.json")
    report = DoctorReport(
        incident_title="Cortensor Session Missing",
        overall_status="critical",
        cortensor_readiness="Blocked",
        root_cause_summary="session_id=0 in completion mode",
        findings=[
            DiagnosticFinding(
                code="CORTENSOR_SESSION_MISSING",
                severity="critical",
                component="providers.cortensor.session_id",
                evidence="session_id=0",
                remediation_code="fix_cortensor_session",
                explanation="Completion mode needs positive session ID",
            )
        ],
        recommended_fix_codes=["fix_cortensor_session"],
    )
    rb_id = store.record_resolution(
        report=report,
        applied_fixes=["fix_cortensor_session"],
        verified=True,
        session_id="test-session-1",
    )
    assert rb_id.startswith("rb-")

    matched = store.find_matching_runbook({"CORTENSOR_SESSION_MISSING"})
    assert matched is not None
    assert matched["runbook_id"] == rb_id
    assert matched["verified"] is True


def test_upstream_pr_771_empty_storage_path_fix_shipped_in_openminion_0_1_23_plus(
    tmp_path: Path,
) -> None:
    """Verify our merged upstream PR #771 fix is active in OpenMinion >=0.1.23 (including 0.1.25)."""
    env = {
        "OPENMINION_HOME": str(tmp_path),
        "OPENMINION_DATA_ROOT": str(tmp_path / ".openminion"),
    }
    expected_default = (tmp_path / ".openminion" / "state" / "openminion.db").resolve()
    version_tuple = tuple(int(p) for p in openminion.__version__.split(".")[:3])
    if version_tuple >= (0, 1, 23):
        # Literal "" resolves identically to None -> <data_root>/state/openminion.db
        assert resolve_database_path("", env=env) == expected_default
        assert resolve_database_path(None, env=env) == expected_default
        # Whitespace filenames remain intact per maintainer spec on PR #771
        assert resolve_database_path("   ", env=env) == (tmp_path / ".openminion" / "   ").resolve()
    else:
        assert resolve_database_path("", env=env) == (tmp_path / ".openminion").resolve()

    assert resolve_database_path("state/openminion.db", env=env) == expected_default


def test_build_doctor_runtime_config_has_no_plaintext_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_COMPATIBLE_API_KEY", "sk-never-write-me-to-disk")
    monkeypatch.setenv("OPENAI_COMPATIBLE_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("OPENAI_COMPATIBLE_MODEL", "test-model")
    cfg_path, agent_id = build_doctor_runtime_config(
        tmp_path, enable_cordoctor_plugin=True
    )
    raw = cfg_path.read_text(encoding="utf-8")
    assert "sk-never-write-me-to-disk" not in raw
    assert agent_id == "cordoctor"
    assert '"cordoctor"' in raw


def test_router_simulator_healthy_poi_and_portal_v1() -> None:
    with CortensorRouterSimulator(profile="healthy") as sim:
        res_v2 = probe_cortensor_poi_sla_sync(sim.completions_url, rounds=3)
        assert res_v2["ok"] is True
        assert res_v2["poi_verdict"] == "PASS"
        assert res_v2["poi_agreement"] == 1.0
        assert res_v2["detected_issues"] == []
        assert len(res_v2["evidence_sha256"]) == 64

        res_portal = probe_cortensor_poi_sla_sync(
            sim.portal_v1_url, rounds=2, api_mode="openai_chat"
        )
        assert res_portal["ok"] is True
        assert res_portal["poi_verdict"] == "PASS"
        assert res_portal["poi_agreement"] == 1.0


def test_router_simulator_detects_poi_consensus_drift() -> None:
    with CortensorRouterSimulator(profile="poi_drift") as sim:
        res = probe_cortensor_poi_sla_sync(sim.completions_url, rounds=3, poi_min_agreement=0.75)
        assert res["ok"] is False
        assert res["poi_verdict"] == "CRITICAL_DRIFT"
        assert res["poi_agreement"] < 0.75
        codes = {i["code"] for i in res["detected_issues"]}
        assert "POI_CONSENSUS_DRIFT" in codes


def test_router_simulator_detects_empty_urn_content() -> None:
    with CortensorRouterSimulator(profile="empty_urn_timeout") as sim:
        res = probe_cortensor_poi_sla_sync(sim.completions_url, rounds=3)
        assert res["ok"] is False
        assert res["empty_urn_count"] >= 1
        codes = {i["code"] for i in res["detected_issues"]}
        assert "CORTENSOR_EMPTY_URN_CONTENT" in codes


def test_router_simulator_detects_sla_latency_breach() -> None:
    with CortensorRouterSimulator(profile="sla_degraded", degraded_delay_ms=45.0) as sim:
        res = probe_cortensor_poi_sla_sync(
            sim.completions_url, rounds=3, latency_sla_ms=50.0
        )
        assert res["ok"] is False
        assert res["p95_ms"] > 50.0
        codes = {i["code"] for i in res["detected_issues"]}
        assert "CORTENSOR_SLA_BREACH" in codes


def test_quarantine_drifting_router_writes_signed_directive(tmp_path: Path) -> None:
    ws = materialize_scenario("poi-consensus-drift", tmp_path / "poi-ws")
    res = json.loads(apply_workspace_remediation(str(ws), "quarantine_drifting_router"))
    assert res["ok"] is True
    q_path = ws / "router_quarantine.json"
    assert q_path.is_file()
    directive = json.loads(q_path.read_text(encoding="utf-8"))
    assert directive["action"] == "QUARANTINE_ROUTER"
    assert directive["operator_approved"] is True
    assert len(directive["directive_sha256"]) == 64

    cfg = json.loads((ws / "agents.json").read_text(encoding="utf-8"))
    assert cfg["providers"]["cortensor"]["quarantined"] is True


def test_manifest_plugin_discovery_checksum_and_apiruntime_mount(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    discovered = discover_plugin_manifests([PLUGINS_DIR], verify_checksums=True)
    assert len(discovered) == 1
    assert discovered[0].manifest.id == "cordoctor"
    assert discovered[0].manifest.version == "0.2.0"

    mod = load_plugin_module(discovered[0])
    assert hasattr(mod, "REGISTRAR")

    # Mount natively inside a real OpenMinion 0.1.25 APIRuntime
    monkeypatch.setenv("OPENAI_COMPATIBLE_API_KEY", "sk-offline-mount-check")
    monkeypatch.setenv("OPENAI_COMPATIBLE_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("OPENAI_COMPATIBLE_MODEL", "test-model")
    with CorDoctorEngine(runtime_root=tmp_path / "rt", enable_plugin=True) as engine:
        xray = engine.runtime_xray(run_stream_probe=False)
        assert xray["openminion_version"] == openminion.__version__
        assert "plugin.cordoctor.inspect_workspace" in xray["cordoctor_plugin_tools"]
        assert "plugin.cordoctor.probe_poi_sla" in xray["cordoctor_plugin_tools"]
        assert xray["durable_audit_log_active"] is True
        assert xray["session_timeline_supported"] is True
        assert len(xray["xray_sha256"]) == 64


def test_plugin_handlers_execute_workspace_and_poi_checks(tmp_path: Path) -> None:
    discovered = discover_plugin_manifests([PLUGINS_DIR], verify_checksums=True)
    mod = load_plugin_module(discovered[0])
    ws = materialize_scenario("cortensor-router-broken", tmp_path / "ws")

    insp = mod._handle_inspect({"workspace_dir": str(ws)}, None)
    assert insp["ok"] is True
    assert insp["data"]["config_analysis"]["issue_count"] >= 2

    with CortensorRouterSimulator(profile="poi_drift") as sim:
        probe = mod._handle_poi_probe({"endpoint_url": sim.completions_url, "rounds": 3}, None)
        assert probe["ok"] is False
        assert probe["data"]["poi_verdict"] == "CRITICAL_DRIFT"


def test_cli_probe_router_and_html_workbench_export(tmp_path: Path) -> None:
    probe_json = tmp_path / "probe.json"
    rc_ok = cli_main(["probe-router", "--sim-profile", "healthy", "--json-out", str(probe_json)])
    assert rc_ok == 0
    assert json.loads(probe_json.read_text(encoding="utf-8"))["poi_verdict"] == "PASS"

    rc_drift = cli_main(["probe-router", "--sim-profile", "poi_drift"])
    assert rc_drift == 1

    html = build_workbench_html(
        [
            {
                "_label": "Unit Test Receipt",
                "session_id": "cordoctor-test",
                "openminion_version": openminion.__version__,
                "approval_mode": "allow_once",
                "remediation_executed": True,
                "receipt_sha256": canonical_sha256_digest({"test": True}),
                "report": {
                    "incident_title": "Test Incident",
                    "overall_status": "critical",
                    "cortensor_readiness": "Blocked",
                    "root_cause_summary": "Summary",
                    "findings": [],
                    "recommended_fix_codes": [],
                    "matched_runbook_id": None,
                },
                "security_audit": {
                    "secret_hygiene_ok": True,
                    "policy_posture": "Clean",
                    "risk_items": [],
                },
                "metrics": [],
            }
        ]
    )
    assert "CorDoctor v0.2.0" in html
    assert "Unit Test Receipt" in html
    assert "PR #771" in html


@pytest.mark.live
def test_live_end_to_end_cordoctor_poi_drift_heal(tmp_path: Path) -> None:
    if not (
        os.environ.get("OPENAI_COMPATIBLE_API_KEY")
        or os.environ.get("CORTENSOR_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
    ):
        pytest.skip("No live LLM API key configured in environment")

    ws = materialize_scenario("poi-consensus-drift", tmp_path / "poi-drift-ws")
    with CortensorRouterSimulator(profile="poi_drift") as sim:
        with CorDoctorEngine(runtime_root=tmp_path / "rt") as engine:
            outcome = engine.run_workflow(
                ws,
                heal=True,
                approval_mode="allow_once",
                router_probe_url=sim.completions_url,
            )
            assert outcome.poi_probe is not None
            assert outcome.poi_probe["poi_verdict"] == "CRITICAL_DRIFT"
            assert outcome.remediation_executed is True
            assert (ws / "router_quarantine.json").is_file()
            assert outcome.verification is not None
            assert outcome.verification.resolved is True
            assert outcome.saved_runbook_id is not None
            assert len(outcome.receipt_sha256) == 64
            assert "plugin.cordoctor.inspect_workspace" in outcome.plugin_tools_loaded
