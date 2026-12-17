"""Offline unit tests for WP-3 runtime bridges, workbench and doctor workflow."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from openminion.api import AgentOutputValidationError, APIRuntime, ProviderError, TurnTimeoutError

from minion_xray.analyzer import BLOAT_RUN_ID, CACHE_RUN_ID, load_demo_traces
from minion_xray.models import (
    PROVIDER_PRESETS,
    DiagnosisReport,
    ProviderSettings,
    WorkbenchTurnRequest,
    WSEvent,
    WSEventType,
)
from minion_xray.runtime.approval_hub import ApprovalHub, ApprovalRequestPayload
from minion_xray.runtime.config_bridge import ManagedConfigBridge, SettingsStore
from minion_xray.runtime.doctor import _MAIN, DoctorWorkflow, DoctorWorkflowError
from minion_xray.runtime.workbench import WorkbenchRunner
from minion_xray.storage.db import TraceStore


def _settings(tmp_path: Path, **overrides: Any) -> ProviderSettings:
    base = ProviderSettings(
        preset="deepseek",
        model="deepseek-chat",
        upstream_base_url="https://api.deepseek.com/v1",
        api_key="sk-super-secret-123456",
        workspace_dir=str(tmp_path / "ws"),
        permission_mode="ask",
    )
    return base.model_copy(update=overrides) if overrides else base


@pytest.fixture
def store(tmp_path: Path) -> Any:
    instance = TraceStore(tmp_path / "trace.db")
    try:
        yield instance
    finally:
        instance.close()


def _wait_until(predicate: Any, timeout: float = 10.0) -> Any:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if result := predicate():
            return result
        time.sleep(0.01)
    return None


def _event(events: list[WSEvent], kind: WSEventType, timeout: float = 10.0) -> WSEvent:
    found = _wait_until(lambda: next((e for e in list(events) if e.type is kind), None), timeout)
    assert found is not None, f"missing {kind.value}"
    return found


def _chunk(kind: str, sequence: int, data: dict[str, Any]) -> Any:
    return SimpleNamespace(kind=kind, sequence=sequence, data=data)


class _FakeAgent:
    def __init__(self, result: Any = None, error: BaseException | None = None) -> None:
        self.result, self.error, self.calls = result, error, []

    def run(self, message: str, **kwargs: Any) -> Any:
        self.calls.append((message, kwargs))
        if self.error is not None:
            raise self.error
        return self.result


def _load_runtime(cfg: Any) -> APIRuntime:
    return APIRuntime.from_config_path(
        str(cfg.config_path), home_root=str(cfg.home_dir), data_root=str(cfg.data_root)
    )


def _request_batch(
    hub: ApprovalHub, payloads: list[ApprovalRequestPayload]
) -> tuple[dict[str, str], list[threading.Thread]]:
    results: dict[str, str] = {}
    threads = [
        threading.Thread(
            target=lambda p=p: results.__setitem__(p.approval_id, hub.request_approval(p))
        )
        for p in payloads
    ]
    for thread in threads:
        thread.start()
    return results, threads


def test_settings_store_masks_and_retains_api_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    settings = SettingsStore(tmp_path, default_workspace=tmp_path / "default-ws")
    assert settings.get_view().has_api_key is False
    assert settings.get_settings().workspace_dir == str(tmp_path / "default-ws")
    view = settings.save_settings(_settings(tmp_path))
    assert view.has_api_key and view.api_key_masked == "********3456"
    non_secret = (tmp_path / "settings.json").read_text(encoding="utf-8")
    secret = (tmp_path / ".secrets.json").read_text(encoding="utf-8")
    assert "sk-super-secret-123456" not in non_secret and "sk-super-secret-123456" in secret
    kept = settings.save_settings(_settings(tmp_path, api_key="", model="deepseek-reasoner"))
    assert kept.model == "deepseek-reasoner" and kept.has_api_key
    assert settings.get_settings().api_key == "sk-super-secret-123456"
    assert "sk-super-secret-123456" not in settings.get_view().model_dump_json()
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-env-secret-abcdef")
    env_view = SettingsStore(tmp_path / "env-store").get_view()
    assert env_view.has_api_key and env_view.api_key_masked == "********cdef"


def test_settings_store_persists_per_preset_profiles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for env_name in ("CUSTOM_API_KEY", "OPENCODE_API_KEY", "DEEPSEEK_API_KEY"):
        monkeypatch.delenv(env_name, raising=False)
    store = SettingsStore(tmp_path, default_workspace=tmp_path / "ws")
    custom = _settings(
        tmp_path,
        preset="custom",
        model="my-custom-model",
        upstream_base_url="https://custom.example/v1",
        custom_label="My Local Gateway",
        api_key="sk-custom-secret-1111",
        workspace_dir=str(tmp_path / "custom-ws"),
    )
    store.save_settings(custom)
    raw = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert raw["preset"] == "custom" and raw["custom_label"] == "My Local Gateway"
    assert raw["preset_configs"]["custom"] == {
        "model": "my-custom-model",
        "upstream_base_url": "https://custom.example/v1",
        "custom_label": "My Local Gateway",
    }
    assert "sk-custom-secret-1111" not in json.dumps(raw)
    go = _settings(
        tmp_path,
        preset="opencode_go",
        model="glm-5.3",
        upstream_base_url="https://opencode.ai/inference/go/openai/v1",
        custom_label="",
        api_key="sk-opencode-secret-2222",
        workspace_dir=str(tmp_path / "go-ws"),
    )
    store.save_settings(go)
    profiles = store.get_preset_profiles()
    assert set(profiles) == set(PROVIDER_PRESETS)
    custom_profile = profiles["custom"]
    assert custom_profile.model == "my-custom-model"
    assert custom_profile.upstream_base_url == "https://custom.example/v1"
    assert custom_profile.custom_label == "My Local Gateway"
    assert custom_profile.has_api_key is True
    assert custom_profile.api_key_masked == "********1111"
    assert "sk-custom-secret-1111" not in custom_profile.model_dump_json()
    go_profile = profiles["opencode_go"]
    assert go_profile.model == "glm-5.3" and go_profile.has_api_key
    assert go_profile.api_key_masked == "********2222"
    default_profile = profiles["openai"]
    assert default_profile.model == PROVIDER_PRESETS["openai"].default_model
    assert default_profile.upstream_base_url == PROVIDER_PRESETS["openai"].upstream_base_url
    assert default_profile.custom_label == "" and default_profile.has_api_key is False
    upstreams = store.get_all_upstreams()
    assert upstreams["custom"] == "https://custom.example/v1"
    assert upstreams["opencode_go"] == "https://opencode.ai/inference/go/openai/v1"
    assert upstreams["openai"] == PROVIDER_PRESETS["openai"].upstream_base_url
    store.save_settings(
        _settings(
            tmp_path,
            preset="deepseek",
            model="deepseek-reasoner",
            upstream_base_url="https://api.deepseek.com/v1",
            api_key="",
            workspace_dir=str(tmp_path / "deepseek-ws"),
        )
    )
    after = store.get_preset_profiles()
    assert after["custom"].model == "my-custom-model"
    assert after["custom"].upstream_base_url == "https://custom.example/v1"
    assert after["custom"].custom_label == "My Local Gateway"
    assert after["custom"].has_api_key and after["custom"].api_key_masked.endswith("1111")
    assert after["opencode_go"].has_api_key and after["opencode_go"].api_key_masked.endswith("2222")
    assert after["deepseek"].model == "deepseek-reasoner"
    assert after["deepseek"].has_api_key is False
    secrets = json.loads((tmp_path / ".secrets.json").read_text(encoding="utf-8"))
    assert secrets["custom"] == "sk-custom-secret-1111"
    assert secrets["opencode_go"] == "sk-opencode-secret-2222"
    assert store.get_settings().preset == "deepseek"
    assert store.get_settings().model == "deepseek-reasoner"


def test_settings_store_migrates_legacy_openrouter_and_old_format(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    for env_name in ("CUSTOM_API_KEY", "OPENCODE_API_KEY", "DEEPSEEK_API_KEY"):
        monkeypatch.delenv(env_name, raising=False)
    legacy = {
        "preset": "openrouter",
        "model": "openai/gpt-4.1-mini",
        "upstream_base_url": "https://openrouter.ai/api/v1",
        "workspace_dir": str(tmp_path / "old-ws"),
        "permission_mode": "ask",
        "preset_configs": {
            "custom": {
                "model": "kept-model",
                "upstream_base_url": "https://kept.example/v1",
                "custom_label": "Kept",
            },
            "openrouter": {
                "model": "legacy",
                "upstream_base_url": "https://legacy.example/v1",
                "custom_label": "",
            },
        },
    }
    (tmp_path / "settings.json").write_text(json.dumps(legacy), encoding="utf-8")
    (tmp_path / ".secrets.json").write_text(
        json.dumps({"openrouter": "sk-legacy", "custom": "sk-kept-9876"}), encoding="utf-8"
    )
    store = SettingsStore(tmp_path, default_workspace=tmp_path / "default-ws")
    with caplog.at_level("WARNING"):
        settings = store.get_settings()
    assert settings.preset == "deepseek"
    assert settings.model == PROVIDER_PRESETS["deepseek"].default_model
    assert settings.workspace_dir == str(tmp_path / "default-ws")
    assert any("openrouter" in record.getMessage() for record in caplog.records)
    profiles = store.get_preset_profiles()
    assert "openrouter" not in profiles
    assert profiles["custom"].model == "kept-model"
    assert profiles["custom"].custom_label == "Kept"
    assert profiles["custom"].has_api_key and profiles["custom"].api_key_masked.endswith("9876")
    assert store.get_all_upstreams()["custom"] == "https://kept.example/v1"
    store.save_settings(_settings(tmp_path, api_key=""))
    raw = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert raw["preset"] == "deepseek"
    assert "openrouter" not in raw["preset_configs"]
    assert raw["preset_configs"]["custom"]["model"] == "kept-model"
    assert raw["preset_configs"]["deepseek"]["model"] == "deepseek-chat"
    old_dir = tmp_path / "old"
    old_dir.mkdir()
    old = {
        "preset": "custom",
        "model": "old-model",
        "upstream_base_url": "http://old.example/v1",
        "workspace_dir": str(old_dir / "ws"),
        "permission_mode": "read_only",
    }
    (old_dir / "settings.json").write_text(json.dumps(old), encoding="utf-8")
    old_store = SettingsStore(old_dir, default_workspace=old_dir / "default")
    old_settings = old_store.get_settings()
    assert old_settings.preset == "custom" and old_settings.model == "old-model"
    old_profiles = old_store.get_preset_profiles()
    assert old_profiles["custom"].model == "old-model"
    assert old_profiles["custom"].upstream_base_url == "http://old.example/v1"
    assert old_profiles["custom"].custom_label == ""
    assert old_store.get_all_upstreams()["custom"] == "http://old.example/v1"


def test_config_bridge_proxy_url_and_runtime_load(tmp_path: Path) -> None:
    settings = SettingsStore(tmp_path)
    settings.save_settings(_settings(tmp_path))
    bridge = ManagedConfigBridge(tmp_path, 8791)
    expected = "http://127.0.0.1:8791/proxy/deepseek/run_abc"
    assert bridge.build_proxy_base_url("deepseek", "run_abc") == expected
    cfg = bridge.write_run_config("run_abc", settings.get_settings())
    assert cfg.config_path == tmp_path / "runs" / "run_abc" / "agents.json"
    raw = json.loads(cfg.config_path.read_text(encoding="utf-8"))
    provider = raw["providers"]["openai"]
    assert cfg.proxy_base_url == expected and provider["base_url"] == expected
    assert provider["model"] == "deepseek-chat" and provider["api_key"] == "sk-super-secret-123456"
    assert raw["action_policy"]["allow_read_only_without_prompt"] is True
    runtime = _load_runtime(cfg)
    posture = runtime.runtime_posture()
    runtime.close()
    assert posture["agent"] == "minion_xray"
    for mode, rule_mode in (("ask", ""), ("read_only", "block"), ("workspace_auto", "auto")):
        mode_settings = settings.get_settings().model_copy(update={"permission_mode": mode})
        mode_cfg = bridge.write_run_config(f"run_{mode}", mode_settings)
        policy = json.loads(mode_cfg.config_path.read_text(encoding="utf-8"))["action_policy"]
        if rule_mode:
            assert any(rule["mode"] == rule_mode for rule in policy["rules"])
        else:
            assert policy["rules"] == []
        _load_runtime(mode_cfg).close()
    echo_cfg = bridge.write_run_config(
        "run_echo", settings.get_settings(), provider_override="echo"
    )
    echo_raw = json.loads(echo_cfg.config_path.read_text(encoding="utf-8"))
    assert echo_raw["agents"]["minion_xray"]["provider"] == "echo" and "providers" not in echo_raw
    _load_runtime(echo_cfg).close()


def test_approval_hub_lifecycle() -> None:
    events: list[WSEvent] = []
    hub = ApprovalHub(emit_event=events.append, default_timeout_s=5.0)
    payloads = [
        ApprovalRequestPayload("a1", "run1", "turn1", "workbench", "shell.exec", {"c": "ls"}, "r"),
        ApprovalRequestPayload("a2", "run1", "turn2", "doctor", "file.write", {}, "w"),
    ]
    results, threads = _request_batch(hub, payloads)
    assert _wait_until(lambda: len(hub.pending_approvals("run1")) == 2)
    assert hub.pending_approvals("other") == []
    assert hub.resolve("a1", "allow_once") is True
    assert hub.resolve("unknown", "deny") is False
    assert hub.resolve("a2", "deny") is True and hub.resolve("a1", "allow_once") is False
    for thread in threads:
        thread.join(timeout=2.0)
        assert not thread.is_alive()
    assert results == {"a1": "allow_once", "a2": "deny"} and hub.pending_approvals() == []
    resolved = [e.payload for e in events if e.type is WSEventType.WORKBENCH_APPROVAL_RESOLVED]
    decisions = {p["approval_id"]: p["decision"] for p in resolved}
    assert decisions == {"a1": "allow_once", "a2": "deny"}
    timed = ApprovalRequestPayload("t1", "run-t", "turn-t", "workbench", "file.write", {}, "t")
    assert hub.request_approval(timed, timeout_s=0.03) == "deny" and hub.pending_approvals() == []
    assert events[-1].type is WSEventType.WORKBENCH_APPROVAL_RESOLVED
    assert events[-1].payload == {"approval_id": "t1", "decision": "deny"}
    cancel_payloads = [
        ApprovalRequestPayload("c1", "run-a", "turn-a", "workbench", "file.write", {}, "a"),
        ApprovalRequestPayload("c2", "run-b", "turn-b", "doctor", "file.edit", {}, "b"),
    ]
    cancel_results, cancel_threads = _request_batch(hub, cancel_payloads)
    assert _wait_until(lambda: len(hub.pending_approvals()) == 2)
    assert hub.cancel_run_approvals("run-a") == 1 and hub.cancel_run_approvals("run-a") == 0
    cancel_threads[0].join(timeout=1.0)
    assert not cancel_threads[0].is_alive() and cancel_results["c1"] == "deny"
    assert len(hub.pending_approvals("run-b")) == 1 and hub.cancel_all() == 1
    cancel_threads[1].join(timeout=1.0)
    assert not cancel_threads[1].is_alive() and cancel_results["c2"] == "deny"
    assert hub.pending_approvals() == []


def _make_workbench(tmp_path: Path, store: TraceStore, events: list[WSEvent]) -> WorkbenchRunner:
    settings = SettingsStore(tmp_path)
    settings.save_settings(_settings(tmp_path))
    return WorkbenchRunner(
        store=store,
        settings_store=settings,
        config_bridge=ManagedConfigBridge(tmp_path, 8765),
        approval_hub=ApprovalHub(emit_event=events.append),
        emit_event=events.append,
        provider_override="echo",
    )


def _install_fake_runtime(runner: WorkbenchRunner, approval_id: str) -> dict[str, Any]:
    state: dict[str, Any] = {"closed": False, "cancelled": False, "resolved": [], "payload": None}
    approval = {
        "phase": "requested",
        "approval_id": approval_id,
        "tool_name": "shell.exec",
        "args": {"cmd": "echo hi"},
        "risk_summary": "runs shell",
    }
    chunks = [
        _chunk("status", 1, {"status_key": "working"}),
        _chunk("future_unknown_kind", 2, {"ignored": True}),
        _chunk("approval", 3, approval),
        _chunk("final_text", 4, {"text": "done after approval"}),
    ]

    def submit(*, payload: dict[str, Any]) -> Any:
        state["payload"] = payload
        return handle

    def resolve(*, approval_id: str, decision: str) -> bool:
        state["resolved"].append((approval_id, decision))
        return True

    handle = SimpleNamespace(
        stream=lambda: iter(chunks),
        resolve_approval=resolve,
        result=lambda: SimpleNamespace(
            final_text="done after approval", errors=[], metadata={"thread_id": "thread-9"}
        ),
        cancel=lambda: state.__setitem__("cancelled", True),
    )
    runtime = SimpleNamespace(submit_turn=submit, close=lambda: state.__setitem__("closed", True))
    runner._create_runtime = lambda cfg: runtime  # type: ignore[method-assign]
    return state


def test_workbench_echo_stream_and_diagnostics(tmp_path: Path, store: TraceStore) -> None:
    events: list[WSEvent] = []
    runner = _make_workbench(tmp_path, store, events)
    try:
        response = runner.start_turn(
            WorkbenchTurnRequest(message="hello workbench", session_id="sess-wb")
        )
        assert response.status == "accepted" and response.session_id == "sess-wb"
        completed = _event(events, WSEventType.WORKBENCH_COMPLETED, timeout=20.0)
        assert completed.run_id == response.run_id
        assert completed.payload["turn_id"] == response.turn_id
        assert completed.payload["errors"] == []
        assert "hello workbench" in completed.payload["final_text"]
        chunks = [e for e in events if e.type is WSEventType.WORKBENCH_CHUNK]
        assert any(e.payload["kind"] == "final_text" for e in chunks)
        detail = store.get_run_detail(response.run_id)
        assert detail is not None and detail.source == "live" and detail.status == "completed"
        diagnostics = runner.get_runtime_diagnostics(response.run_id)
        assert isinstance(diagnostics["runtime_posture"], dict)
        assert isinstance(diagnostics["tool_inventory_report"], (dict, list))
        assert "error" not in diagnostics["runtime_posture"]
    finally:
        runner.shutdown()


def test_workbench_fake_stream_unknown_approval_and_close(
    tmp_path: Path, store: TraceStore
) -> None:
    events: list[WSEvent] = []
    runner = _make_workbench(tmp_path, store, events)
    state = _install_fake_runtime(runner, "appr-42")
    try:
        response = runner.start_turn(
            WorkbenchTurnRequest(
                message="approve me",
                resume=True,
                thread_id="thread-0",
                permission_mode="workspace_auto",
            )
        )
        requested = _event(events, WSEventType.WORKBENCH_APPROVAL_REQUESTED)
        assert requested.run_id == response.run_id
        assert requested.payload["approval_id"] == "appr-42"
        assert requested.payload["source"] == "workbench"
        pending = runner.approval_hub.pending_approvals(response.run_id)
        assert len(pending) == 1 and pending[0].tool_name == "shell.exec"
        assert runner.approval_hub.resolve("appr-42", "allow_once") is True
        completed = _event(events, WSEventType.WORKBENCH_COMPLETED)
        assert completed.payload["final_text"] == "done after approval"
        assert completed.payload["thread_id"] == "thread-9" and completed.payload["errors"] == []
        assert state["closed"] is True and state["resolved"] == [("appr-42", "allow_once")]
        payload = state["payload"]
        assert payload["deliver"] is False and payload["resume"] is True
        assert payload["thread_id"] == "thread-0" and payload["permission_mode"] == "auto"
        kinds = {e.payload["kind"] for e in events if e.type is WSEventType.WORKBENCH_CHUNK}
        assert kinds == {"status", "approval", "final_text"}
        detail = store.get_run_detail(response.run_id)
        assert detail is not None and detail.status == "completed"
    finally:
        runner.shutdown()


def test_workbench_cancel_turn_denies_pending_approval(tmp_path: Path, store: TraceStore) -> None:
    events: list[WSEvent] = []
    runner = _make_workbench(tmp_path, store, events)
    state = _install_fake_runtime(runner, "appr-9")
    try:
        response = runner.start_turn(WorkbenchTurnRequest(message="cancel me"))
        _event(events, WSEventType.WORKBENCH_APPROVAL_REQUESTED)
        assert runner.cancel_turn(response.turn_id) is True
        assert runner.cancel_turn("turn_missing") is False
        completed = _event(events, WSEventType.WORKBENCH_COMPLETED)
        assert completed.payload["turn_id"] == response.turn_id
        assert state["cancelled"] is True and state["closed"] is True
        assert state["resolved"] == [("appr-9", "deny")]
        assert runner.cancel_turn(response.turn_id) is False
    finally:
        runner.shutdown()


def _doctor(
    tmp_path: Path, store: TraceStore, *, agent_factory: Any = None
) -> tuple[DoctorWorkflow, ApprovalHub, list[WSEvent]]:
    events: list[WSEvent] = []
    settings = SettingsStore(tmp_path)
    settings.save_settings(_settings(tmp_path))
    hub = ApprovalHub(emit_event=events.append)
    workflow = DoctorWorkflow(
        store=store,
        settings_store=settings,
        config_bridge=ManagedConfigBridge(tmp_path, 8765),
        approval_hub=hub,
        emit_event=events.append,
        agent_factory=agent_factory,
    )
    return workflow, hub, events


def test_doctor_tools_and_approval_callback(tmp_path: Path, store: TraceStore) -> None:
    load_demo_traces(store)
    workflow, hub, events = _doctor(tmp_path, store)
    tools = workflow.build_tools()
    assert [t.tool_decl.name for t in tools] == [
        "get_trace_overview",
        "get_cache_bust_details",
        "get_bloat_and_loop_evidence",
        "export_optimization_patch",
    ]
    assert all(t.tool_decl.min_scope == "READ_ONLY" for t in tools[:3])
    overview = tools[0](CACHE_RUN_ID)
    assert (
        f"Run: {CACHE_RUN_ID}" in overview
        and "calls=6" in overview
        and "cache_bust=True" in overview
    )
    busts = tools[1](CACHE_RUN_ID)
    assert "Cache-bust events" in busts and "prev_snippet:" in busts and "wasted=658" in busts
    evidence = tools[2](BLOAT_RUN_ID)
    assert "BLOAT_TOOL_OUTPUT" in evidence and "Top segments" in evidence
    workspace = tmp_path / "ws"
    for bad_name in ("../evil.txt", "nested/../../evil.txt"):
        with pytest.raises(ValueError):
            tools[3](BLOAT_RUN_ID, bad_name, "bad")
    assert not (workspace / "evil.txt").exists()
    result = tools[3](BLOAT_RUN_ID, "cache/fix.md", "optimized prompt")
    target = workspace / ".minion-xray-patches" / "cache" / "fix.md"
    assert target.read_text(encoding="utf-8") == "optimized prompt" and str(target) in result
    callback = workflow.make_approval_callback(CACHE_RUN_ID)
    cb_results: dict[str, bool] = {}
    thread = threading.Thread(
        target=lambda: cb_results.setdefault(
            "ok", callback("export_optimization_patch", {"filename": "p.md"}, "dr-appr-1")
        )
    )
    thread.start()
    assert _wait_until(lambda: len(hub.pending_approvals(CACHE_RUN_ID)) == 1)
    pending = hub.pending_approvals()[0]
    assert pending.source == "doctor" and pending.approval_id == "dr-appr-1"
    assert pending.tool_name == "export_optimization_patch" and pending.args == {"filename": "p.md"}
    assert "export_optimization_patch" in pending.risk_summary
    requested = _event(events, WSEventType.WORKBENCH_APPROVAL_REQUESTED)
    assert requested.run_id == CACHE_RUN_ID and requested.payload["source"] == "doctor"
    assert hub.resolve("dr-appr-1", "allow_once") is True
    thread.join(timeout=2.0)
    assert not thread.is_alive() and cb_results["ok"] is True
    assert (
        _event(events, WSEventType.WORKBENCH_APPROVAL_RESOLVED).payload["decision"] == "allow_once"
    )


@pytest.mark.parametrize("handoff_tool", ["transfer_to_cache_auditor", "transfer_to_tool_auditor"])
def test_doctor_approval_callback_auto_approves_readonly_handoffs(
    tmp_path: Path, store: TraceStore, handoff_tool: str
) -> None:
    workflow, hub, events = _doctor(tmp_path, store)
    callback = workflow.make_approval_callback(CACHE_RUN_ID)
    assert callback(handoff_tool, {"message": "audit"}, f"handoff-{handoff_tool}") is True
    assert hub.pending_approvals(CACHE_RUN_ID) == []
    assert events == []


def test_doctor_create_agent_uses_string_tool_names_for_subagents(
    tmp_path: Path, store: TraceStore
) -> None:
    settings = SettingsStore(tmp_path)
    settings.save_settings(_settings(tmp_path))
    bridge = ManagedConfigBridge(tmp_path, 8765)
    workflow, _, _ = _doctor(tmp_path, store)
    cfg = bridge.write_run_config(
        "doctor-agent-test", settings.get_settings(), provider_override="echo"
    )
    tools = workflow.build_tools()
    agent, runtime = workflow._create_agent(
        cfg, tools, workflow.make_approval_callback(CACHE_RUN_ID)
    )
    try:
        assert isinstance(runtime, APIRuntime)
        assert agent.tools == [
            "get_trace_overview",
            "get_cache_bust_details",
            "get_bloat_and_loop_evidence",
            "export_optimization_patch",
            "transfer_to_cache_auditor",
            "transfer_to_tool_auditor",
        ]
        assert len(agent._tool_family_builders) == 4
        assert [h.resolved_name() for h in agent.handoffs] == [
            "transfer_to_cache_auditor",
            "transfer_to_tool_auditor",
        ]
        cache_target = agent.handoffs[0].target
        tool_target = agent.handoffs[1].target
        assert cache_target.name == "cache_auditor" and tool_target.name == "tool_auditor"
        assert cache_target._tool_family_builders == []
        assert tool_target._tool_family_builders == []
        assert set(cache_target.tools) == {"get_trace_overview", "get_cache_bust_details"}
        assert set(tool_target.tools) == {"get_bloat_and_loop_evidence", "get_trace_overview"}
        assert all(isinstance(name, str) for name in [*cache_target.tools, *tool_target.tools])
    finally:
        runtime.close()


def test_doctor_prompt_owns_diagnosis_report_json_schema(tmp_path: Path, store: TraceStore) -> None:
    load_demo_traces(store)
    workflow, _, _ = _doctor(tmp_path, store)
    detail = store.get_run_detail(CACHE_RUN_ID)
    assert detail is not None
    assert "DiagnosisReport" not in _MAIN and "JSON" not in _MAIN
    for marker in ("cache_auditor", "tool_auditor", "export_optimization_patch"):
        assert marker in _MAIN
    prompt = workflow._prompt(CACHE_RUN_ID, detail, False)
    assert "DiagnosisReport" in prompt and "JSON" in prompt and "0-100" in prompt
    for field in (
        "run_id",
        "health_score",
        "executive_summary",
        "root_causes",
        "recommendations",
        "cache_audit_summary",
        "tool_audit_summary",
    ):
        assert field in prompt
    assert "export a patch" in workflow._prompt(CACHE_RUN_ID, detail, True).lower()


@pytest.mark.parametrize(
    ("case", "expected_code"),
    [
        ("success", ""),
        ("recovery", ""),
        ("provider", "PROVIDER_ERROR"),
        ("timeout", "TURN_TIMEOUT"),
        ("validation", "OUTPUT_VALIDATION_ERROR"),
    ],
)
def test_doctor_diagnose_outcomes(
    tmp_path: Path, store: TraceStore, case: str, expected_code: str
) -> None:
    load_demo_traces(store)
    report = DiagnosisReport(run_id="ignored", health_score=82, executive_summary="Cache bust")
    state: dict[str, Any] = {}
    if case == "success":
        agent = _FakeAgent(
            SimpleNamespace(output=report, text="", session_id="om-sess", run_id="om-run")
        )
    elif case == "recovery":
        payload = json.dumps({"run_id": "x", "health_score": 91, "executive_summary": "Rec"})
        raw = f"prefix\n```json\n{payload}\n```\nsuffix"
        agent = _FakeAgent(error=AgentOutputValidationError("bad", raw_text=raw))
    else:
        errors: dict[str, BaseException] = {
            "provider": ProviderError("upstream down", code="502"),
            "timeout": TurnTimeoutError("timed out"),
            "validation": AgentOutputValidationError("no json", raw_text="plain"),
        }
        agent = _FakeAgent(error=errors[case])

    def factory(cfg: Any, tools: Any, cb: Any) -> tuple[Any, Any]:
        state.update(cfg=cfg, tools=tools, cb=cb)
        return agent, SimpleNamespace(close=lambda: state.__setitem__("closed", True))

    workflow, _, events = _doctor(tmp_path, store, agent_factory=factory)
    if not expected_code:
        result = workflow.diagnose_run(CACHE_RUN_ID)
        assert result.run_id == CACHE_RUN_ID and state["closed"] is True
        assert result.health_score == (82 if case == "success" else 91)
        detail = store.get_run_detail(CACHE_RUN_ID)
        assert detail is not None and detail.diagnosis_status == "completed"
        assert _event(events, WSEventType.DOCTOR_COMPLETED).run_id == CACHE_RUN_ID
        if case == "success":
            assert (
                result.openminion_session_id == "om-sess" and result.openminion_run_id == "om-run"
            )
            message, kwargs = agent.calls[0]
            assert "Diagnose trace run" in message and kwargs["approval_callback"] is state["cb"]
            assert kwargs["resume"] is False and state["cfg"].config_path.exists()
            assert (
                detail.latest_diagnosis is not None and detail.latest_diagnosis.health_score == 82
            )
            workflow.start_diagnosis_async(CACHE_RUN_ID)
            workflow.shutdown(timeout_s=5.0)
            assert _wait_until(
                lambda: sum(e.type is WSEventType.DOCTOR_COMPLETED for e in events) == 2
            )
            assert len(agent.calls) == 2
    else:
        with pytest.raises(DoctorWorkflowError) as info:
            workflow.diagnose_run(CACHE_RUN_ID)
        assert info.value.error_code == expected_code and state["closed"] is True
        detail = store.get_run_detail(CACHE_RUN_ID)
        assert detail is not None and detail.diagnosis_status == "failed"
        failed = _event(events, WSEventType.DOCTOR_FAILED)
        assert failed.run_id == CACHE_RUN_ID and failed.payload["error_code"] == expected_code
        assert "message" in failed.payload
