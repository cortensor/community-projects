"""Tests for APIRuntime.submit_turn() streaming, idempotency, approvals, cancellation, and ledger."""

from __future__ import annotations

from pathlib import Path

import pytest
from openminion.base.config import (
    ActionPolicyMatchConfig,
    ActionPolicyRuleConfig,
    AgentProfileConfig,
    OpenMinionConfig,
    save_config,
)

from cortensor_bridge.ledger import CutoverLedger
from cortensor_bridge.simulator import CortensorFaultSimulator
from cortensor_bridge.workbench import build_bridge_runtime, submit_cutover_turn


def _make_local_openai_runtime(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    base_url: str,
):
    monkeypatch.setenv("SIM_API_KEY", "dummy-local-key")
    cfg = OpenMinionConfig()
    cfg.agents["default"] = AgentProfileConfig(
        name="default",
        provider="openai",
        default_channel="console",
    )
    cfg.default_agent = "default"
    cfg.providers.openai.api_key_env = "SIM_API_KEY"
    cfg.providers.openai.base_url = base_url
    cfg.providers.openai.model = "sim-oss-20b"
    cfg.enabled_plugins = ["cortensor_bridge"]
    cfg.action_policy.rules = [
        ActionPolicyRuleConfig(
            match=ActionPolicyMatchConfig(
                tool_name="plugin.cortensor_bridge.write_cutover_profile"
            ),
            mode="ask",
        )
    ]
    cfg.runtime.process_mode = "single-process"
    cfg.runtime.daemon_auto_start = False
    cfg.runtime.log_level = "ERROR"
    cfg.storage.path = str(tmp_path / "state.db")
    cfg_path = tmp_path / "agents.json"
    save_config(cfg, str(cfg_path))
    return build_bridge_runtime(
        cfg_path,
        home_root=tmp_path / "home",
        data_root=tmp_path / "data",
    )


def test_submit_turn_idempotency_replay_and_conflict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ledger = CutoverLedger(tmp_path / "ledger.db")
    with CortensorFaultSimulator("healthy_portal") as sim:
        runtime = _make_local_openai_runtime(tmp_path, monkeypatch, sim.openai_base_url)
        try:
            first = submit_cutover_turn(
                runtime,
                ledger,
                request_id="req-idem-1",
                message="Check portal readiness",
                session_id="cutover-idem-s1",
                idempotency_key="cutover-key-1",
                allowed_tools=[],
                timeout_seconds=30.0,
            )
            assert first.errors == []
            assert "CUTOVER_SIM_COMPLETE" in first.final_text
            assert [c["sequence"] for c in first.chunks] == sorted(
                c["sequence"] for c in first.chunks
            )

            replay = submit_cutover_turn(
                runtime,
                ledger,
                request_id="req-idem-2",
                message="Check portal readiness",
                session_id="cutover-idem-s1",
                idempotency_key="cutover-key-1",
                allowed_tools=[],
                timeout_seconds=30.0,
            )
            assert replay.errors == []
            assert replay.final_text == first.final_text

            conflict = submit_cutover_turn(
                runtime,
                ledger,
                request_id="req-idem-3",
                message="Different message under same key",
                session_id="cutover-idem-s1",
                idempotency_key="cutover-key-1",
                allowed_tools=[],
                timeout_seconds=30.0,
            )
            assert len(conflict.errors) == 1
            assert conflict.errors[0]["code"] == "turn_failed"
            assert len(ledger.list_requests()) == 3
        finally:
            runtime.close()


def test_submit_turn_streamed_approval_allow_vs_deny_and_cancel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ledger = CutoverLedger(tmp_path / "ledger.db")

    # 1) Deny leaves cutover target directory untouched
    deny_out = tmp_path / "deny_out"
    with CortensorFaultSimulator(
        "approval_tool_call",
        approval_tool_args={
            "output_dir": str(deny_out),
            "target_mode": "cortensor-portal",
            "base_url": "https://api.cortensor.app/v1",
            "model": "oss-20b",
        },
    ) as sim:
        runtime = _make_local_openai_runtime(tmp_path / "deny", monkeypatch, sim.openai_base_url)
        try:
            denied = submit_cutover_turn(
                runtime,
                ledger,
                request_id="req-deny",
                message="Write cutover profile",
                session_id="cutover-deny-s1",
                approval_decision="deny",
                allowed_tools=["plugin.cortensor_bridge.write_cutover_profile"],
                forced_tools=["plugin.cortensor_bridge.write_cutover_profile"],
                timeout_seconds=30.0,
            )
            assert len(denied.approval_events) == 1
            assert not (deny_out / "agents.cortensor.json").exists()
        finally:
            runtime.close()

    # 2) Allow_once executes the plugin tool and writes verified receipt
    allow_out = tmp_path / "allow_out"
    with CortensorFaultSimulator(
        "approval_tool_call",
        approval_tool_args={
            "output_dir": str(allow_out),
            "target_mode": "cortensor-router",
            "base_url": "http://127.0.0.1:8080/api/v2/completions",
            "model": "gpt-oss-20b",
            "session_ids": [1, 2],
        },
    ) as sim:
        runtime = _make_local_openai_runtime(tmp_path / "allow", monkeypatch, sim.openai_base_url)
        try:
            allowed = submit_cutover_turn(
                runtime,
                ledger,
                request_id="req-allow",
                message="Write cutover profile",
                session_id="cutover-allow-s1",
                approval_decision="allow_once",
                allowed_tools=["plugin.cortensor_bridge.write_cutover_profile"],
                forced_tools=["plugin.cortensor_bridge.write_cutover_profile"],
                timeout_seconds=30.0,
            )
            assert allowed.errors == []
            assert len(allowed.approval_events) == 1
            assert (allow_out / "agents.cortensor.json").exists()
            assert (allow_out / "cutover_receipt.json").exists()
        finally:
            runtime.close()

    # 3) Cancel mid-approval aborts before writing
    cancel_out = tmp_path / "cancel_out"
    with CortensorFaultSimulator(
        "approval_tool_call",
        approval_tool_args={"output_dir": str(cancel_out)},
    ) as sim:
        runtime = _make_local_openai_runtime(tmp_path / "cancel", monkeypatch, sim.openai_base_url)
        try:
            cancelled = submit_cutover_turn(
                runtime,
                ledger,
                request_id="req-cancel",
                message="Write cutover profile",
                session_id="cutover-cancel-s1",
                cancel_on_approval=True,
                allowed_tools=["plugin.cortensor_bridge.write_cutover_profile"],
                forced_tools=["plugin.cortensor_bridge.write_cutover_profile"],
                timeout_seconds=30.0,
            )
            assert cancelled.cancelled is True
            assert not (cancel_out / "agents.cortensor.json").exists()
            rows = ledger.list_requests()
            assert any(row["status"] == "cancelled" for row in rows)
        finally:
            runtime.close()


def test_submit_turn_sequential_same_session_executes_distinct_turns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ledger = CutoverLedger(tmp_path / "ledger.db")
    with CortensorFaultSimulator("healthy_portal") as sim:
        runtime = _make_local_openai_runtime(tmp_path / "seq", monkeypatch, sim.openai_base_url)
        try:
            t1 = submit_cutover_turn(
                runtime,
                ledger,
                request_id="req-seq-1",
                message="First turn on session",
                session_id="cutover-seq-s1",
                allowed_tools=[],
                timeout_seconds=30.0,
            )
            t2 = submit_cutover_turn(
                runtime,
                ledger,
                request_id="req-seq-2",
                message="Second turn on same session",
                session_id="cutover-seq-s1",
                allowed_tools=[],
                timeout_seconds=30.0,
            )
            assert t1.errors == []
            assert t2.errors == []
            assert t2.stats.get("llm_calls", 0) > 0
            assert "CUTOVER_SIM_COMPLETE" in t2.final_text
        finally:
            runtime.close()
