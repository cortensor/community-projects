"""Automated tests for Cortensor OpenMinion Verifier (>= 16 tests, unittest)."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib import request as urlrequest

from agent.cortensor_client import (
    CortensorClient,
    CortensorConfig,
    NodeInferenceResult,
    classify_empty_cortensor_response,
    normalize_cortensor_base_url,
    resolve_cortensor_api_mode,
)
from agent.scoring import evaluate_poi_consensus, pairwise_similarity_matrix
from agent.sdk_bridge import (
    Agent,
    AgentOutputValidationError,
    APIRuntime,
    Handoff,
    TurnTimeoutError,
    subagent,
    tool,
)
from agent.workflow import (
    BUILDING_BLOCKS_SCORECARD,
    dispatch_cortensor_node,
    run_verification,
)
from ui.server import create_server


class TestOpenMinionSDKPrimitives(unittest.TestCase):
    def test_tool_decorator_attaches_read_only_metadata_and_family_spec(self) -> None:
        @tool(min_scope="READ_ONLY", idempotent=True, tags=("audit",))
        def probe_fn(target: str) -> str:
            """Probe a target."""
            return f"ok:{target}"

        self.assertEqual(probe_fn("node1"), "ok:node1")
        self.assertEqual(probe_fn.tool_decl.name, "probe_fn")
        self.assertEqual(probe_fn.tool_decl.min_scope, "READ_ONLY")
        self.assertTrue(probe_fn.tool_decl.idempotent)
        family = probe_fn.tool_family_spec()
        self.assertEqual(len(family.tools), 1)
        self.assertEqual(family.tools[0].name, "probe_fn")

    def test_agent_structured_output_recovers_second_json_object_in_prose(self) -> None:
        runtime = APIRuntime(
            handler=lambda _p: {
                "body": 'Note: snippet {"ignored": 1} then final {"verdict": "HIGH_RISK", "score": 95}'
            }
        )
        with Agent(name="extractor", runtime=runtime, output_type=dict) as agent:
            res = agent.run("audit")
        self.assertIsInstance(res.output, dict)
        self.assertEqual(res.output["verdict"], "HIGH_RISK")

    def test_agent_output_validation_error_on_non_json(self) -> None:
        runtime = APIRuntime(handler=lambda _p: {"body": "plain text without braces"})
        with Agent(name="bad_out", runtime=runtime, output_type=dict) as agent:
            with self.assertRaises(AgentOutputValidationError) as ctx:
                agent.run("audit")
        self.assertIn("plain text", ctx.exception.raw_text)

    def test_subagent_carries_isolated_lineage_context(self) -> None:
        runtime = APIRuntime()
        with Agent(name="coordinator", runtime=runtime) as parent:
            child = subagent(
                parent,
                name="miner_probe_0",
                tools=[dispatch_cortensor_node],
                timeout_seconds=45,
            )
            self.assertIsNotNone(child.subagent_context)
            assert child.subagent_context is not None
            self.assertEqual(child.subagent_context.parent_agent_id, "coordinator")
            self.assertEqual(child.subagent_context.child_agent_id, "miner_probe_0")
            self.assertEqual(child.subagent_context.timeout_seconds, 45)
            self.assertIn("dispatch_cortensor_node", child.subagent_context.tool_allowlist)

    def test_handoff_approval_callback_enforces_pause_allow_and_deny(self) -> None:
        runtime = APIRuntime()
        with Agent(name="auditor", runtime=runtime) as auditor:
            handoff = Handoff(target=auditor, name="transfer_to_auditor")
            with Agent(
                name="coord",
                runtime=runtime,
                handoffs=[handoff],
                forced_tools=["transfer_to_auditor"],
            ) as coord:
                paused = coord.run("check")
                self.assertEqual(paused.run_state, "paused")
                self.assertEqual(paused.metadata.get("respond_kind"), "policy_confirmation_prompt")

                denied = coord.run("check", approval_callback=lambda *_a: False)
                self.assertEqual(denied.run_state, "denied")

                allowed = coord.run("check", approval_callback=lambda *_a: True)
                self.assertEqual(allowed.run_state, "completed")

    def test_idempotency_key_deduplicates_exact_and_rejects_conflicting_payload(self) -> None:
        runtime = APIRuntime()
        with Agent(name="idem_agent", runtime=runtime, session_id="s-1") as agent:
            first = agent.run("same prompt", idempotency_key="req-42")
            second = agent.run("same prompt", idempotency_key="req-42")
            self.assertEqual(first.id, second.id)
            with self.assertRaises(ValueError):
                agent.run("different prompt", idempotency_key="req-42")

    def test_turn_cancellation_raises_timeout_error_before_execution(self) -> None:
        runtime = APIRuntime()
        cancel_ev = threading.Event()
        cancel_ev.set()
        with Agent(name="cancel_agent", runtime=runtime) as agent:
            with self.assertRaises(TurnTimeoutError):
                agent.run("hello", cancel_event=cancel_ev)

    def test_runtime_turn_handle_stream_and_approval_validation(self) -> None:
        runtime = APIRuntime()
        handle = runtime.submit_turn(payload={"message": "stream test", "session_id": "s-stream"})
        chunks = list(handle.stream())
        self.assertGreaterEqual(len(chunks), 3)
        self.assertEqual([c.sequence for c in chunks], list(range(1, len(chunks) + 1)))
        self.assertEqual(chunks[0].schema_version, "openminion.turn-stream.v1")
        self.assertEqual(handle.result().status, "completed")

        handle.register_approval("appr-1")
        self.assertTrue(handle.resolve_approval(approval_id="appr-1", decision="allow_once"))
        self.assertFalse(handle.resolve_approval(approval_id="stale-99", decision="deny"))
        with self.assertRaises(ValueError):
            handle.resolve_approval(approval_id="appr-1", decision="allow_forever")


class TestCortensorClientPatches(unittest.TestCase):
    def test_url_mode_classifier_fixes_portal_chat_completions_bug(self) -> None:
        # Upstream openminion 0.1.25 adapter.py:823 misclassifies /v1/chat/completions
        # as cortensor_completion. Verify our patched classifier fixes it.
        self.assertEqual(
            resolve_cortensor_api_mode(
                configured_mode="auto",
                base_url="https://api.cortensor.app/v1/chat/completions",
            ),
            "openai_chat",
        )
        self.assertEqual(
            resolve_cortensor_api_mode(
                configured_mode="auto",
                base_url="http://127.0.0.1:8080/api/v2/completions",
            ),
            "cortensor_completion",
        )
        self.assertEqual(
            normalize_cortensor_base_url("http://127.0.0.1:8080/api/v1/completions"),
            "http://127.0.0.1:8080/api/v2/completions",
        )

    def test_empty_response_classifier_does_not_misclassify_task_id_as_urn(self) -> None:
        # Response has task_id metadata and empty content, NO urn: reference -> EMPTY_PAYLOAD
        err_plain = classify_empty_cortensor_response(
            {"task_id": "tsk-123", "choices": [{"message": {"content": ""}}]}
        )
        self.assertEqual(err_plain.code, "EMPTY_PAYLOAD")

        # Actual pending URN -> EMPTY_URN_CONTENT
        err_urn = classify_empty_cortensor_response(
            {"result": "urn:blob:cortensor:abc123", "choices": [{"message": {"content": ""}}]}
        )
        self.assertEqual(err_urn.code, "EMPTY_URN_CONTENT")

        # Completely malformed payload -> MALFORMED_PAYLOAD
        err_bad = classify_empty_cortensor_response({"unexpected": True})
        self.assertEqual(err_bad.code, "MALFORMED_PAYLOAD")

    def test_real_healthcheck_detects_missing_api_key_in_live_mode(self) -> None:
        cfg_live_no_key = CortensorConfig(mode="live", api_key="")
        hc_fail = CortensorClient(cfg_live_no_key).healthcheck()
        self.assertFalse(hc_fail["ok"])
        self.assertTrue(any("CORTENSOR_API_KEY" in issue for issue in hc_fail["issues"]))

        cfg_offline = CortensorConfig(mode="offline")
        hc_ok = CortensorClient(cfg_offline).healthcheck()
        self.assertTrue(hc_ok["ok"])
        self.assertEqual(hc_ok["execution_mode"], "offline")


class TestPoIConsensusAndScoring(unittest.TestCase):
    def test_similarity_matrix_is_symmetric_with_unit_diagonal(self) -> None:
        client = CortensorClient(CortensorConfig(mode="offline"))
        nodes = client.query_nodes_parallel(
            prompt="test", system_prompt="json", scenario_id="smart_contract_audit", node_count=5
        )
        mat = pairwise_similarity_matrix(nodes)
        self.assertEqual(len(mat), 5)
        for i in range(5):
            self.assertEqual(mat[i][i], 1.0)
            for j in range(5):
                self.assertAlmostEqual(mat[i][j], mat[j][i], places=4)
                self.assertGreaterEqual(mat[i][j], 0.0)
                self.assertLessEqual(mat[i][j], 1.0)

    def test_consensus_isolates_byzantine_rogue_node_and_passes_quorum(self) -> None:
        client = CortensorClient(CortensorConfig(mode="offline"))
        nodes = client.query_nodes_parallel(
            prompt="audit withdraw",
            system_prompt="json",
            scenario_id="smart_contract_audit",
            node_count=5,
        )
        report = evaluate_poi_consensus(nodes)
        self.assertTrue(report.poi_passed)
        self.assertEqual(report.consensus_verdict, "HIGH_RISK")
        self.assertEqual(report.honest_quorum_count, 4)
        self.assertEqual(report.outlier_node_ids, ["cor-miner-rogue9"])
        self.assertGreater(report.overall_rubric_score, 85.0)
        self.assertGreater(report.latency_stdev_ms, 500.0)

    def test_provider_error_node_is_flagged_as_outlier(self) -> None:
        base_payload = {
            "verdict": "SAFE",
            "confidence": 0.9,
            "summary": "All invariants hold across every checked execution path in this module.",
            "findings": ["Invariant A holds", "Invariant B holds"],
            "citations": ["SPEC-1", "SPEC-2"],
        }
        nodes = [
            NodeInferenceResult(
                node_id=f"n{i}",
                session_id=100 + i,
                region="us-east-1",
                model="oss-20b",
                api_mode="openai_chat",
                output_text=json.dumps(base_payload),
                parsed_json=base_payload,
                latency_ms=500 + i * 20,
            )
            for i in range(3)
        ]
        nodes.append(
            NodeInferenceResult(
                node_id="n_err",
                session_id=199,
                region="eu-west-1",
                model="oss-20b",
                api_mode="openai_chat",
                output_text="",
                parsed_json=None,
                latency_ms=1200,
                error_code="EMPTY_URN_CONTENT",
                error_message="pending urn",
            )
        )
        report = evaluate_poi_consensus(nodes)
        self.assertIn("n_err", report.outlier_node_ids)
        self.assertEqual(report.honest_quorum_count, 3)
        self.assertTrue(report.poi_passed)


class TestWorkflowReplayAndWebInspector(unittest.TestCase):
    def test_end_to_end_workflow_writes_valid_trace_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            trace_file = Path(tmpdir) / "trace.json"
            trace = run_verification(
                scenario_id="financial_risk_policy",
                mode="offline",
                save_trace_path=trace_file,
            )
            self.assertTrue(trace_file.exists())
            reloaded = json.loads(trace_file.read_text(encoding="utf-8"))
            self.assertEqual(reloaded["trace_id"], trace["trace_id"])
            self.assertEqual(reloaded["consensus_report"]["consensus_verdict"], "ESCALATE_APPROVAL")
            self.assertEqual(len(reloaded["subagent_contexts"]), 5)
            self.assertGreaterEqual(len(reloaded["turn_stream"]), 15)
            self.assertEqual(len(reloaded["building_blocks_scorecard"]), len(BUILDING_BLOCKS_SCORECARD))

    def test_denied_handoff_skips_auditor_signoff(self) -> None:
        trace = run_verification(
            scenario_id="cortensor_poi_grounding",
            mode="offline",
            approve_handoff=False,
        )
        self.assertEqual(trace["handoff_audit"]["coordinator_run_state"], "denied")
        self.assertTrue(trace["handoff_audit"]["auditor_output"]["skipped"])

    def test_web_inspector_http_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            trace_file = Path(tmpdir) / "sample.json"
            server = create_server(host="127.0.0.1", port=0, trace_path=trace_file)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"http://127.0.0.1:{port}"
                with urlrequest.urlopen(f"{base}/") as resp:
                    html = resp.read().decode("utf-8")
                    self.assertEqual(resp.status, 200)
                    self.assertIn("Cortensor OpenMinion Verifier", html)

                with urlrequest.urlopen(f"{base}/api/health") as resp:
                    hc = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(hc["ok"])

                with urlrequest.urlopen(f"{base}/api/trace/latest") as resp:
                    latest = json.loads(resp.read().decode("utf-8"))
                    self.assertIn("consensus_report", latest)

                with urlrequest.urlopen(f"{base}/api/building-blocks") as resp:
                    bb = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(len(bb["building_blocks"]), 10)

                req = urlrequest.Request(
                    f"{base}/api/run",
                    data=json.dumps({"scenario_id": "smart_contract_audit", "nodes": 5, "mode": "offline"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urlrequest.urlopen(req) as resp:
                    ran = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(ran["consensus_report"]["consensus_verdict"], "HIGH_RISK")
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
