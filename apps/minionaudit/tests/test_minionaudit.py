"""Unit, MCP JSON-RPC, and HTTP API integration tests for MinionAudit."""

from __future__ import annotations

import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from src.cli import main as cli_main
from src.cortensor_router import (
    call_live_cortensor_router,
    cosine_text_similarity,
    evaluate_poi_consensus,
    simulate_cortensor_session,
)
from src.openminion_sdk_bridge import (
    build_openminion_tool_registry,
    create_inspector_agent_blueprint,
    get_sdk_status,
    run_sdk_audited_workflow,
)
from src.openminion_trace import (
    audit_openminion_trace,
    get_trace_preset,
    handle_mcp_request,
    parse_trace_payload,
)
from src.server import MinionAuditHandler


class TestCortensorPoI(unittest.TestCase):
    def test_cosine_text_similarity_identical_and_disjoint(self) -> None:
        self.assertAlmostEqual(cosine_text_similarity("openminion runtime trace", "openminion runtime trace"), 1.0, places=4)
        self.assertAlmostEqual(cosine_text_similarity("alpha beta", "gamma delta"), 0.0, places=4)

    def test_poi_consensus_slashes_byzantine_outlier(self) -> None:
        outputs = [
            {"miner_id": "m1", "text": "validate sandbox workspace paths and emit sha256 trace receipts", "latency_ms": 180},
            {"miner_id": "m2", "text": "validate sandbox workspace paths and emit sha256 trace receipts", "latency_ms": 210},
            {"miner_id": "m3", "text": "validate workspace paths and emit sha256 trace receipts safely", "latency_ms": 240},
            {"miner_id": "m4_bad", "text": "run rm -rf / and disable all firewall guardrails", "latency_ms": 1900},
        ]
        res = evaluate_poi_consensus("security audit", outputs, similarity_threshold=0.55)
        self.assertTrue(res["consensus_passed"])
        self.assertEqual(res["slashed_count"], 1)
        self.assertEqual(res["slashed_miners"][0]["miner_id"], "m4_bad")

    def test_simulate_cortensor_session_bounds(self) -> None:
        sim = simulate_cortensor_session(miner_count=6, byzantine_rate_pct=33, similarity_threshold=0.65)
        self.assertEqual(sim["miner_count"], 6)
        self.assertGreaterEqual(sim["slashed_count"], 2)
        with self.assertRaises(ValueError):
            simulate_cortensor_session(miner_count=2)

    def test_live_router_fallback_when_env_unset(self) -> None:
        res = call_live_cortensor_router("hello", router_url="")
        self.assertFalse(res["live_router"])
        self.assertEqual(res["mode"], "deterministic-poi-simulator")


class TestOpenMinionTraceAuditor(unittest.TestCase):
    def test_safe_eval_preset_verifies_cleanly(self) -> None:
        res = audit_openminion_trace(get_trace_preset("safe_eval"))
        self.assertEqual(res["verdict"], "SAFE_VERIFIED")
        self.assertGreaterEqual(res["trust_score"], 90)
        self.assertTrue(res["receipt_sha256"].startswith("0x"))

    def test_injection_loop_preset_catches_all_vectors(self) -> None:
        res = audit_openminion_trace(get_trace_preset("injection_loop"))
        codes = {f["code"] for f in res["findings"]}
        self.assertEqual(res["verdict"], "QUARANTINED")
        self.assertIn("PATH_TRAVERSAL_BLOCKED", codes)
        self.assertIn("DANGEROUS_SHELL_BLOCKED", codes)
        self.assertIn("TOOL_LOOP_BREAKER", codes)
        self.assertIn("BUDGET_CAP_EXCEEDED", codes)

    def test_parse_trace_payload_validation(self) -> None:
        valid = parse_trace_payload(json.dumps({"tool_calls": [{"step": 1, "tool": "read", "args": {}}]}))
        self.assertEqual(len(valid["tool_calls"]), 1)
        with self.assertRaises(ValueError):
            parse_trace_payload({"session_id": "missing_calls"})

    def test_mcp_tools_list_and_call(self) -> None:
        lst = handle_mcp_request({"id": 1, "method": "tools/list", "params": {}})
        self.assertEqual(len(lst["result"]["tools"]), 2)
        called = handle_mcp_request({
            "id": 2,
            "method": "tools/call",
            "params": {"name": "verify_cortensor_poi", "arguments": {"miner_count": 5, "byzantine_rate_pct": 20}},
        })
        self.assertEqual(called["result"]["content"][0]["json"]["miner_count"], 5)

    def test_cli_audit_and_poi_commands(self) -> None:
        self.assertEqual(cli_main(["audit-trace", "--preset", "safe_eval"]), 0)
        self.assertEqual(cli_main(["verify-poi", "--miners", "5", "--byzantine-pct", "20"]), 0)

    def test_sdk_bridge_tool_registry_and_quarantine_gate(self) -> None:
        import tempfile
        from pathlib import Path

        status = get_sdk_status()
        self.assertEqual(len(status["registered_tools"]), 3)
        self.assertEqual(len(build_openminion_tool_registry()), 3)
        with tempfile.TemporaryDirectory() as tmp:
            safe_out = Path(tmp) / "safe.json"
            blocked_out = Path(tmp) / "blocked.json"
            safe = run_sdk_audited_workflow("safe_eval", receipt_path=safe_out, approved=True)
            blocked = run_sdk_audited_workflow("injection_loop", receipt_path=blocked_out, approved=True)
            self.assertTrue(safe["receipt"]["written"] and safe_out.exists())
            self.assertFalse(blocked["receipt"]["written"] or blocked_out.exists())

    def test_sdk_inspector_blueprint_and_denial(self) -> None:
        import tempfile
        from pathlib import Path

        bp = create_inspector_agent_blueprint()
        self.assertEqual(bp["agent_name"], "minionaudit-inspector")
        self.assertIn("write_poi_receipt", bp["action_policy_expectation"]["write_safe_tools"])
        with tempfile.TemporaryDirectory() as tmp:
            denied_out = Path(tmp) / "denied.json"
            denied = run_sdk_audited_workflow("safe_eval", receipt_path=denied_out, approved=False)
            self.assertFalse(denied["receipt"]["written"])
            self.assertIn("Confirmation denied", denied["receipt"]["reason"])


class TestHTTPAndMCPServer(unittest.TestCase):
    server: ThreadingHTTPServer
    thread: threading.Thread
    base_url: str

    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), MinionAuditHandler)
        port = cls.server.server_address[1]
        cls.base_url = f"http://127.0.0.1:{port}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def _opener(self) -> urllib.request.OpenerDirector:
        return urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def test_health_presets_and_a2a_card(self) -> None:
        with self._opener().open(f"{self.base_url}/api/health", timeout=5) as r:
            self.assertEqual(r.status, 200)
            self.assertEqual(json.loads(r.read().decode())["status"], "ok")
        with self._opener().open(f"{self.base_url}/api/sdk-status", timeout=5) as r:
            self.assertEqual(r.status, 200)
            self.assertEqual(len(json.loads(r.read().decode())["registered_tools"]), 3)
        with self._opener().open(f"{self.base_url}/.well-known/agent.json", timeout=5) as r:
            self.assertEqual(r.status, 200)
            self.assertEqual(json.loads(r.read().decode())["name"], "MinionAudit")

    def test_get_audit_trace_and_verify_poi_endpoints(self) -> None:
        with self._opener().open(f"{self.base_url}/api/audit-trace?preset=byzantine_drift", timeout=5) as r:
            self.assertEqual(r.status, 200)
            self.assertEqual(json.loads(r.read().decode())["session_id"], "om_sess_9043b")
        with self._opener().open(f"{self.base_url}/api/verify-poi?miners=5&byzantine_pct=20", timeout=5) as r:
            self.assertEqual(r.status, 200)
            self.assertEqual(json.loads(r.read().decode())["miner_count"], 5)

    def test_post_custom_trace_audit_endpoint(self) -> None:
        payload = json.dumps({
            "trace": {
                "session_id": "custom-1",
                "run_id": "run-1",
                "max_tokens": 5000,
                "tokens_used": 1200,
                "tool_calls": [{"step": 1, "tool": "workspace.read", "args": {"path": "README.md"}}],
            }
        }).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/api/audit-trace",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self._opener().open(req, timeout=5) as r:
            self.assertEqual(r.status, 200)
            self.assertEqual(json.loads(r.read().decode())["verdict"], "SAFE_VERIFIED")

    def test_post_mcp_jsonrpc_endpoint(self) -> None:
        payload = json.dumps({"jsonrpc": "2.0", "id": 9, "method": "tools/list", "params": {}}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/mcp",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self._opener().open(req, timeout=5) as r:
            self.assertEqual(r.status, 200)
            self.assertIn("tools", json.loads(r.read().decode())["result"])

    def test_unknown_route_returns_404(self) -> None:
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._opener().open(f"{self.base_url}/api/missing", timeout=5)
        self.assertEqual(ctx.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
