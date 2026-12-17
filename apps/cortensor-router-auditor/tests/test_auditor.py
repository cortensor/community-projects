"""Tests for cortensor-router-auditor against real OpenMinion 0.1 runtime."""

from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cortensor_router_auditor.config import AuditorSettings, build_openminion_config
from cortensor_router_auditor.probes import AuditLedger, audit_tool_schema_budget
from cortensor_router_auditor.workflow import run_router_audit


def test_schema_budget_detects_duplicate_defs_and_bloat():
    dup_block = {"type": "object", "properties": {"a": {"type": "string"}}}
    schemas = [
        {"type": "function", "function": {"name": "t1", "parameters": {"$defs": {"TaskCondition": dup_block}}}},
        {"type": "function", "function": {"name": "t2", "parameters": {"$defs": {"TaskCondition": dup_block}}}},
    ]
    metrics = audit_tool_schema_budget(schemas)
    assert metrics.tool_count == 2
    assert metrics.duplicate_schema_blocks == 1
    assert metrics.within_4k_budget is True
    assert any("duplicate nested $defs" in w for w in metrics.warnings)


def test_openminion_config_builds_cleanly():
    cfg = build_openminion_config(AuditorSettings(provider_mode="cortensor", cortensor_session_id=7))
    assert cfg.agents["auditor"].provider == "cortensor"
    assert cfg.providers.cortensor.session_id == 7


def test_audit_ledger_records_and_reads(tmp_path: Path):
    db = tmp_path / "ledger.db"
    with AuditLedger(db) as ledger:
        digest = ledger.record("https://router.local", "echo", "healthy", 95, "ok")
        assert len(digest) == 64
        rows = ledger.recent_for_target("https://router.local")
        assert len(rows) == 1
        assert rows[0]["readiness_score"] == 95


def test_full_openminion_echo_workflow(tmp_path: Path):
    packet = tmp_path / "packet.md"
    result = run_router_audit(
        "http://127.0.0.1:59999/api/v2/completions",
        settings=AuditorSettings(provider_mode="echo"),
        tool_schemas=[],
        ledger_path=tmp_path / "audits.db",
        packet_out_path=packet,
        approve_packet=True,
    )
    assert result.probe.reachable is False
    assert result.verdict.health_status == "unreachable"
    assert result.review.approved is True
    assert packet.exists()
    assert "unreachable" in packet.read_text(encoding="utf-8")
