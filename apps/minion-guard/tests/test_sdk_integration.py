"""Integration tests against real openminion==0.1.26 SDK objects."""

from __future__ import annotations

from pathlib import Path

from openminion import MemoryBundle
from openminion.modules.memory.portability import load_bundle, save_bundle

from minion_guard.agent import collect_runtime_diagnostics
from minion_guard.config import resolve_provider_settings
from minion_guard.tools import WorkspaceContext, build_audit_tools


def test_openminion_tool_decorators_classify_read_only_vs_write_safe(tmp_path: Path) -> None:
    ctx = WorkspaceContext(target_root=tmp_path, output_root=tmp_path / "out")
    tools = {t.tool_decl.name: t for t in build_audit_tools(ctx)}
    assert set(tools) == {
        "scan_workspace_layout",
        "audit_secret_hygiene",
        "inspect_openminion_config",
        "probe_router_health",
        "write_audit_report",
    }
    assert tools["scan_workspace_layout"].tool_decl.min_scope == "READ_ONLY"
    assert tools["scan_workspace_layout"].tool_decl.idempotent is True
    assert tools["write_audit_report"].tool_decl.min_scope == "WRITE_SAFE"
    assert tools["write_audit_report"].tool_decl.idempotent is False


def test_collect_runtime_diagnostics_populates_posture_and_tools(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "unit-test-placeholder")
    settings = resolve_provider_settings("anthropic", model="claude-opus-4-6")
    diag = collect_runtime_diagnostics(settings=settings, storage_root=tmp_path)
    assert diag["ok"] is True
    assert diag["builtin_tools_count"] > 0
    assert "canonical_turn_path" in diag
    assert diag["provider"]["provider"] == "anthropic"


def test_memory_bundle_roundtrip_preserves_audit_items(tmp_path: Path) -> None:
    bundle = MemoryBundle(
        items=[{"type": "audit_summary", "workspace": "demo", "ok": True}],
        metadata={"app": "minion-guard"},
    )
    path = tmp_path / "bundle.json"
    save_bundle(bundle, path)
    loaded = load_bundle(path)
    assert len(loaded.items) == 1
    assert loaded.items[0]["workspace"] == "demo"
    assert loaded.metadata["app"] == "minion-guard"


def test_cortensor_provider_settings_resolve_cleanly(monkeypatch) -> None:
    monkeypatch.setenv("CORTENSOR_SESSION_ID", "42")
    monkeypatch.setenv("CORTENSOR_ROUTER_URL", "http://localhost:5010/api/v1/completions")
    s = resolve_provider_settings("cortensor")
    safe = s.to_safe_dict()
    assert safe["provider"] == "cortensor"
    assert safe["cortensor_session_id"] == 42
    assert safe["endpoint_host"] == "localhost:5010"
