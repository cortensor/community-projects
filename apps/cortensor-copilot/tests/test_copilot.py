"""End-to-end tests for Cortensor Node & Inference Readiness Copilot on OpenMinion 0.1.25."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from cortensor_copilot.mock_servers import DeterministicOpenAICompatServer, MockCortensorRouterServer
from cortensor_copilot.tools import (
    analyze_router_logs,
    apply_config_remediation,
    inspect_cortensor_config,
    probe_cortensor_endpoint,
    query_incident_memory,
)
from cortensor_copilot.workflow import run_readiness_workflow

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "fixtures"


def test_tools_detect_real_cortensor_pitfalls(tmp_path: Path):
    cfg = tmp_path / "broken.json"
    shutil.copy2(FIXTURES / "sample-broken-cortensor.json", cfg)

    res = json.loads(inspect_cortensor_config(str(cfg)))
    assert res["ok"] is True
    ids = {f["id"] for f in res["findings"]}
    assert "CORTENSOR-URL-001" in ids
    assert "CORTENSOR-TIMEOUT-001" in ids
    assert "CORTENSOR-RETRY-001" in ids

    logs = json.loads(analyze_router_logs(str(FIXTURES / "sample-router.log")))
    assert logs["ok"] is True
    assert logs["incident_counts"]["double_chat_url_404"] == 1
    assert logs["incident_counts"]["turn_timeout_45s"] == 1
    assert logs["incident_counts"]["urn_pending_or_empty"] == 1
    assert logs["incident_counts"]["precommit_timeout"] == 1

    mem = json.loads(query_incident_memory(str(FIXTURES / "incident-memory.json"), "timeout"))
    assert mem["ok"] is True
    assert mem["match_count"] >= 1


def test_probe_tool_against_mock_router():
    with MockCortensorRouterServer() as srv:
        res = json.loads(probe_cortensor_endpoint(f"{srv.base_url}/api/v2/completions", "cortensor_completion"))
        assert res["ok"] is True
        assert res["reachable"] is True
        assert res["http_status"] == 200
        assert "active_miners" in res["json_keys"]


def test_apply_remediation_never_writes_raw_api_key(tmp_path: Path):
    cfg = tmp_path / "target.json"
    shutil.copy2(FIXTURES / "sample-broken-cortensor.json", cfg)
    patch = {
        "gateway": {"api_turn_timeout_seconds": 485},
        "providers": {"openai": {"api_key": "SHOULD_NEVER_BE_WRITTEN"}},
    }
    res = json.loads(apply_config_remediation(str(cfg), json.dumps(patch), True))
    assert res["ok"] is True
    assert Path(res["backup_path"]).exists()
    updated = json.loads(cfg.read_text(encoding="utf-8"))
    assert updated["gateway"]["api_turn_timeout_seconds"] == 485
    assert updated["providers"]["openai"]["api_key"] == ""


def test_full_openminion_multi_agent_workflow_e2e(tmp_path: Path):
    """Exercises real OpenMinion APIRuntime, Agent, 5 @tools, Pydantic output_type, subagent, Handoff + approval_callback, and MemoryBundle."""
    target_cfg = tmp_path / "target-agents.json"
    shutil.copy2(FIXTURES / "sample-broken-cortensor.json", target_cfg)
    bundle_path = tmp_path / "incident-memory.json"
    shutil.copy2(FIXTURES / "incident-memory.json", bundle_path)

    with MockCortensorRouterServer() as router_srv:
        with DeterministicOpenAICompatServer(
            target_config_path=str(target_cfg),
            router_url=router_srv.base_url,
            log_path=str(FIXTURES / "sample-router.log"),
            bundle_path=str(bundle_path),
        ) as llm_srv:
            runtime_cfg = tmp_path / "runtime-agents.json"
            runtime_cfg.write_text(
                json.dumps({
                    "default_agent": "copilot-sim",
                    "enabled_channels": ["console"],
                    "gateway": {"api_turn_timeout_seconds": 120},
                    "providers": {
                        "openai": {
                            "api_key": "demo-local-key",
                            "base_url": llm_srv.base_url,
                            "model": "cortensor-sim-oss-20b",
                            "timeout_seconds": 60,
                        }
                    },
                    "agents": {
                        "copilot-sim": {
                            "name": "copilot-sim",
                            "provider": "openai",
                            "default_channel": "console",
                        }
                    },
                }, indent=2),
                encoding="utf-8",
            )

            summary = run_readiness_workflow(
                runtime_config_path=str(runtime_cfg),
                target_config_path=str(target_cfg),
                router_endpoint_url=f"{router_srv.base_url}/api/v2/completions",
                router_log_path=str(FIXTURES / "sample-router.log"),
                incident_bundle_path=str(bundle_path),
                agent_id="copilot-sim",
                apply_remediation=True,
                home_root=tmp_path / "home",
                data_root=tmp_path / "data",
            )

    # 1. Structured ReadinessAuditReport validated
    assert summary.report.status == "blocked"
    assert summary.report.endpoint_reachable is True
    assert len(summary.report.findings) == 3

    # 2. Subagent RemediationPlan validated
    assert len(summary.plan.priority_order) == 3
    assert summary.plan.requires_approval is True

    # 3. Policy approval gate proved BOTH deny and allow_once
    decisions = [e["decision"] for e in summary.approval_events]
    assert "deny" in decisions
    assert "allow_once" in decisions

    # 4. Target config cleanly remediated with backup & 0 remaining findings
    assert target_cfg.with_suffix(".json.bak").exists()
    post_audit = json.loads(inspect_cortensor_config(str(target_cfg)))
    assert post_audit["finding_count"] == 0

    # 5. Incident bundle persisted new audit record (initial 2 + 1 new)
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    assert len(bundle["records"]) == 3
    assert summary.skill_loaded is True


def test_skill_loaded_and_composite_diagnostics_tool():
    from cortensor_copilot.tools import run_full_readiness_diagnostics
    from cortensor_copilot.workflow import load_triage_skill

    skill = load_triage_skill()
    assert "cortensor-readiness-triage" in skill
    assert "detects 3 critical/high findings" in skill

    with MockCortensorRouterServer() as router_srv:
        raw = json.loads(
            run_full_readiness_diagnostics(
                config_path=str(FIXTURES / "sample-broken-cortensor.json"),
                router_endpoint_url=f"{router_srv.base_url}/api/v2/completions",
                log_path=str(FIXTURES / "sample-router.log"),
                bundle_path=str(FIXTURES / "incident-memory.json"),
            )
        )
    assert raw["finding_count"] == 3
    assert raw["endpoint_reachable"] is True
    assert raw["log_incidents"]["double_chat_url_404"] >= 1
    assert len(raw["memory_matches"]) >= 1


def test_fixture_mutation_refused_in_place():
    import pytest

    with pytest.raises(ValueError, match="Refusing to mutate fixture file in-place"):
        run_readiness_workflow(
            runtime_config_path=str(ROOT / "configs" / "agents.json"),
            target_config_path=str(FIXTURES / "sample-broken-cortensor.json"),
            router_endpoint_url="http://127.0.0.1:8080/api/v2/completions",
            router_log_path=str(FIXTURES / "sample-router.log"),
            incident_bundle_path=str(FIXTURES / "incident-memory.json"),
            apply_remediation=True,
        )


def test_compat_proxy_forces_stream_false_and_strips_trailing_bytes():
    import threading
    import urllib.request
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from cortensor_copilot.ninerouter_compat import OpenAIGatewayCompatProxy

    seen_bodies = []

    class _MockUpstream(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            n = int(self.headers.get("Content-Length", "0"))
            seen_bodies.append(json.loads(self.rfile.read(n).decode("utf-8")))
            # Simulate trailing garbage bytes emitted by some OpenAI-compatible gateways
            payload = b'{"id":"cmpl-1","model":"test-cloud","choices":[{"message":{"content":"ok"}}]}trailing'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), _MockUpstream)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        upstream_url = f"http://127.0.0.1:{srv.server_address[1]}/v1"
        with OpenAIGatewayCompatProxy(upstream_url, "test-token") as proxy:
            req = urllib.request.Request(
                f"{proxy.base_url}/chat/completions",
                data=json.dumps({"model": "test-cloud", "max_tokens": 1200, "messages": []}).encode(),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        assert body["id"] == "cmpl-1"
        assert seen_bodies[0]["stream"] is False
        assert seen_bodies[0]["max_tokens"] == 4096
    finally:
        srv.shutdown()
        srv.server_close()
