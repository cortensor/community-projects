"""Integration tests exercising OpenMinion 0.1.26 SDK building blocks end-to-end."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from openminion import (
    Agent,
    AgentOutputValidationError,
    Handoff,
    ProviderError,
    TurnTimeoutError,
    tool,
)
from openminion.modules.tool.framework import derive_tool_specs

from cortensor_poi_sentinel.agent_runner import run_poi_audit, run_streamed_audit
from cortensor_poi_sentinel.mock_router import MockCortensorRouter, MockRouterState
from cortensor_poi_sentinel.runtime_factory import (
    build_isolated_runtime,
    import_audit_memory_bundle,
    summarize_bundle_items,
)
from cortensor_poi_sentinel.tools import EvidenceLedger, build_sentinel_tools


def test_full_poi_audit_clean_and_dirty_workspaces(tmp_path: Path) -> None:
    clean_ws = tmp_path / "clean_ws"
    clean_ws.mkdir()
    (clean_ws / "pyproject.toml").write_text(
        '[project]\nname="clean"\ndependencies=["openminion==0.1.26"]\n',
        encoding="utf-8",
    )

    with MockCortensorRouter() as router:
        bundle_file = tmp_path / "bundle.json"
        report = run_poi_audit(
            workspace_dir=clean_ws,
            state_dir=tmp_path / "state_clean",
            report_dir=tmp_path / "reports_clean",
            provider="cortensor",
            base_url=router.base_v1_url,
            api_mode="openai_chat",
            endpoints=[router.v2_completions_url, router.chat_completions_url],
            expected_keys=["status", "network"],
            write_report=True,
            allow_write_approval=True,
            bundle_path=bundle_file,
        )
        assert report.verdict.verdict == "PASS"
        assert report.verdict.hygiene_issue_count == 0
        assert report.critic.grounded is True
        assert report.consensus is not None and report.consensus.agreement_ratio == 1.0
        assert report.report_path is not None and Path(report.report_path).is_file()
        assert bundle_file.is_file()

        loaded_bundle = import_audit_memory_bundle(bundle_file)
        records = summarize_bundle_items(loaded_bundle)
        assert len(records) == 1
        assert records[0]["verdict"]["verdict"] == "PASS"

    dirty_ws = tmp_path / "dirty_ws"
    dirty_ws.mkdir()
    (dirty_ws / ".env").write_text("OPENMINION_DISABLE_SECURITY_POLICY=true\n", encoding="utf-8")
    with MockCortensorRouter() as router:
        dirty_report = run_poi_audit(
            workspace_dir=dirty_ws,
            state_dir=tmp_path / "state_dirty",
            provider="cortensor",
            base_url=router.base_v1_url,
            api_mode="openai_chat",
        )
        assert dirty_report.verdict.verdict == "FAIL"
        assert dirty_report.verdict.hygiene_issue_count == 1
        assert dirty_report.critic.grounded is True


def test_approval_callback_deny_blocks_write_tool(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    report_dir = tmp_path / "reports"
    with MockCortensorRouter() as router:
        rep = run_poi_audit(
            workspace_dir=ws,
            state_dir=tmp_path / "state",
            report_dir=report_dir,
            provider="cortensor",
            base_url=router.base_v1_url,
            api_mode="openai_chat",
            write_report=True,
            allow_write_approval=False,
        )
        assert rep.report_path is None
        assert not (report_dir / "poi-audit-report.md").exists()


def test_critic_verify_evidence_claims_detects_mismatch(tmp_path: Path) -> None:
    ledger = EvidenceLedger()
    tools = build_sentinel_tools(
        workspace_dir=tmp_path,
        report_dir=tmp_path / "reports",
        ledger=ledger,
    )
    (tmp_path / ".env").write_text("OPENMINION_DISABLE_SECURITY_POLICY=true\n", encoding="utf-8")
    tools["inspect_workspace_config"]("")
    res = json.loads(tools["verify_evidence_claims"](json.dumps({"hygiene_issue_count": 0})))
    assert res["ok"] is True
    assert res["grounded"] is False
    assert any("hygiene_issue_count mismatch" in m for m in res["mismatches"])


def test_streamed_turn_approval_and_idempotency(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    report_dir = tmp_path / "reports"
    ledger = EvidenceLedger()
    tools_map = build_sentinel_tools(workspace_dir=ws, report_dir=report_dir, ledger=ledger)

    with MockCortensorRouter() as router:
        rt = build_isolated_runtime(
            state_dir=tmp_path / "state",
            provider="cortensor",
            base_url=router.base_v1_url,
            api_mode="openai_chat",
        )
        try:
            family = tools_map["write_audit_report"].tool_family_spec()
            rt.tools.exposure_service.register_profiles(family.exposure_profiles)
            for spec in derive_tool_specs(family):
                spec.prompt_visible_runtime_name = True
                rt.tools.add(spec)

            summary = run_streamed_audit(
                runtime=rt,
                message="Write the PoI audit report.",
                session_id="stream-test",
                idempotency_key="idem-key-1",
                approval_decision="allow_once",
                allowed_tools=["write_audit_report"],
                forced_tools=["write_audit_report"],
            )
            assert summary.errors == []
            assert all(v == "openminion.turn-stream.v1" for v in summary.schema_versions)
            assert summary.sequences == sorted(summary.sequences)
            assert any(o.get("decision") == "allow_once" for o in summary.approval_outcomes)
            assert (report_dir / "poi-audit-report.md").is_file()

            # Exact idempotency_key reuse returns identical result without error
            replay = run_streamed_audit(
                runtime=rt,
                message="Write the PoI audit report.",
                session_id="stream-test",
                idempotency_key="idem-key-1",
                approval_decision="allow_once",
                allowed_tools=["write_audit_report"],
                forced_tools=["write_audit_report"],
            )
            assert replay.final_text == summary.final_text

            # Conflicting idempotency_key reuse fails with structured TurnError
            conflict = run_streamed_audit(
                runtime=rt,
                message="Different message with same idempotency key",
                session_id="stream-test",
                idempotency_key="idem-key-1",
                allowed_tools=["write_audit_report"],
                forced_tools=["write_audit_report"],
            )
            assert len(conflict.errors) >= 1
        finally:
            rt.close()


def test_session_isolation_resume_and_handoff(tmp_path: Path) -> None:
    rt = build_isolated_runtime(state_dir=tmp_path / "state", provider="echo")
    try:
        # 1. Session continuity + resume=True parity
        with Agent(name="session-a", runtime=rt, session_id="shared-session") as a1:
            t1 = a1.run("first turn")
        with Agent(name="session-a", runtime=rt, session_id="shared-session") as a2:
            t2 = a2.run("resumed turn", resume=True)
            t3 = a2.run("fresh turn")
            isolated = a2.run("isolated turn", session_id="other-session")

        assert t1.thread_id is not None
        assert t2.thread_id == t1.thread_id
        assert t3.thread_id != t1.thread_id
        assert isolated.session_id == "other-session"

        # 2. Handoff peer registration & runtime posture
        @tool(min_scope="READ_ONLY", idempotent=True)
        def ping_node(node_id: str) -> str:
            return f"node {node_id}: healthy"

        with Agent(
            name="specialist",
            runtime=rt,
            instructions="Check node health.",
            tools=[ping_node],
        ) as specialist:
            with Agent(
                name="coordinator",
                runtime=rt,
                handoffs=[Handoff(target=specialist, name="transfer_to_specialist")],
            ) as coordinator:
                assert "transfer_to_specialist" in coordinator.tools
                posture = rt.runtime_posture()
                assert posture["canonical_turn_path"]
                inventory = rt.tool_inventory_report()
                assert isinstance(inventory, list) and len(inventory) > 0
    finally:
        rt.close()


def test_explicit_error_handling_for_provider_validation_and_timeout(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()

    # 1. ProviderError (HTTP 503)
    with MockCortensorRouter(MockRouterState(mode="provider_error")) as router:
        with pytest.raises(ProviderError):
            run_poi_audit(
                workspace_dir=ws,
                state_dir=tmp_path / "state_err",
                provider="cortensor",
                base_url=router.base_v1_url,
                api_mode="openai_chat",
            )

    # 2. AgentOutputValidationError (malformed JSON verdict)
    with MockCortensorRouter(MockRouterState(mode="malformed_json")) as router:
        with pytest.raises(AgentOutputValidationError):
            run_poi_audit(
                workspace_dir=ws,
                state_dir=tmp_path / "state_bad_json",
                provider="cortensor",
                base_url=router.base_v1_url,
                api_mode="openai_chat",
            )

    # 3. TurnTimeoutError (slow server exceeds turn deadline)
    with MockCortensorRouter(MockRouterState(mode="slow", slow_delay_seconds=3.0)) as router:
        with pytest.raises((TurnTimeoutError, ProviderError)):
            run_poi_audit(
                workspace_dir=ws,
                state_dir=tmp_path / "state_slow",
                provider="cortensor",
                base_url=router.base_v1_url,
                api_mode="openai_chat",
                timeout_seconds=1,
            )


def test_ollama_runtime_uses_native_tools_and_cli_live_flags(tmp_path: Path) -> None:
    from cortensor_poi_sentinel.cli import build_parser

    rt = build_isolated_runtime(
        state_dir=tmp_path / "state_ollama",
        provider="ollama",
        model="qwen2.5:14b",
        timeout_seconds=180,
    )
    try:
        assert rt.config.providers.ollama.model == "qwen2.5:14b"
        assert rt.config.providers.ollama.timeout_seconds == 180
        assert rt.config.providers.ollama.tool_call_strategy == "native"
    finally:
        rt.close()

    args = build_parser().parse_args(
        [
            "audit",
            "examples/sample_cortensor_app",
            "--provider",
            "ollama",
            "--model",
            "qwen2.5:14b",
            "--timeout",
            "180",
            "--report-dir",
            "docs/examples",
        ]
    )
    assert args.provider == "ollama"
    assert args.model == "qwen2.5:14b"
    assert args.timeout == 180
    assert args.report_dir == "docs/examples"
