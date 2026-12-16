"""Unit tests for MinionProbe's read-only OpenMinion project inspector."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from minionprobe.agent import build_default_patch_proposal
from minionprobe.inspector import (
    inspect_environment,
    inspect_openminion_project,
    inspect_sqlite_database,
)


def test_inspect_environment_reports_versions() -> None:
    info = inspect_environment()
    assert info.python_version
    assert info.openminion_version.startswith("0.1.")
    assert info.notes


def test_inspect_broken_fixture_detects_all_issues(broken_project_copy: Path) -> None:
    report = inspect_openminion_project(broken_project_copy)
    assert report.overall_status == "broken"
    assert report.config_valid is False
    codes = {f.code for f in report.findings}
    assert "ACTION_POLICY_INVALID_MODE" in codes
    assert "GATEWAY_TIMEOUT_TOO_LOW" in codes
    assert "RUNTIME_DEMO_MODE_MISMATCH" in codes
    assert "HARDCODED_API_KEY" in codes

    proposal = build_default_patch_proposal(report)
    assert proposal is not None
    assert proposal.patch_updates["action_policy"]["mode"] == "ask"
    assert proposal.patch_updates["gateway"]["api_turn_timeout_seconds"] == 45
    assert proposal.patch_updates["runtime"]["demo_mode"] is False
    assert proposal.patch_updates["providers"]["openai"]["api_key"] == ""


def test_inspect_healthy_project_with_sqlite_and_traces(tmp_path: Path) -> None:
    om_dir = tmp_path / ".openminion"
    state_dir = om_dir / "state"
    state_dir.mkdir(parents=True)

    agents_cfg = {
        "action_policy": {
            "mode": "ask",
            "default_action": "require_confirm",
            "allow_read_only_without_prompt": True,
            "rules": [],
        },
        "agents": {
            "probe": {
                "name": "probe",
                "default_channel": "console",
                "provider": "openai",
            }
        },
        "gateway": {"api_turn_timeout_seconds": 45},
        "runtime": {"demo_mode": False},
        "storage": {"backend": "sqlite", "path": ".openminion/state/openminion.db"},
    }
    (om_dir / "agents.json").write_text(json.dumps(agents_cfg), encoding="utf-8")

    db_path = state_dir / "openminion.db"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, status TEXT);")
    conn.execute("INSERT INTO sessions VALUES ('s1', 'active');")
    conn.commit()
    conn.close()

    trace_path = tmp_path / "run.jsonl"
    trace_path.write_text('{"event_type":"step.complete","ok":true}\n', encoding="utf-8")

    report = inspect_openminion_project(tmp_path)
    assert report.overall_status == "healthy"
    assert report.config_valid is True
    assert len(report.databases) == 1
    assert report.databases[0].integrity_ok is True
    assert report.databases[0].tables["sessions"] == 1
    assert report.traces.files_found == 1
    assert report.traces.total_events == 1
    assert report.traces.malformed_lines == 0


def test_inspect_detects_corrupt_sqlite_and_malformed_jsonl(tmp_path: Path) -> None:
    om_dir = tmp_path / ".openminion"
    state_dir = om_dir / "state"
    state_dir.mkdir(parents=True)
    (om_dir / "agents.json").write_text(
        json.dumps(
            {
                "action_policy": {"mode": "ask"},
                "agents": {"a": {"name": "a", "provider": "echo"}},
            }
        ),
        encoding="utf-8",
    )
    corrupt_db = state_dir / "openminion.db"
    corrupt_db.write_bytes(b"not-a-valid-sqlite-database-header")
    (tmp_path / "broken_trace.jsonl").write_text('{"ok": 1}\n{bad-json\n', encoding="utf-8")

    db_health = inspect_sqlite_database(corrupt_db, "state/openminion.db")
    assert db_health.integrity_ok is False

    report = inspect_openminion_project(tmp_path)
    codes = {f.code for f in report.findings}
    assert "SQLITE_INTEGRITY_FAILED" in codes
    assert "TRACE_MALFORMED_JSONL" in codes
    assert report.overall_status == "broken"


def test_inspect_cortensor_provider_checks(tmp_path: Path) -> None:
    om_dir = tmp_path / ".openminion"
    om_dir.mkdir(parents=True)
    (om_dir / "agents.json").write_text(
        json.dumps(
            {
                "action_policy": {"mode": "ask"},
                "agents": {"cort": {"name": "cort", "provider": "cortensor"}},
                "providers": {
                    "cortensor": {
                        "base_url": "ftp://invalid-endpoint",
                        "timeout_seconds": 60,
                        "precommit_timeout_seconds": 300,
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    report = inspect_openminion_project(tmp_path)
    codes = {f.code for f in report.findings}
    assert "CORTENSOR_INVALID_BASE_URL" in codes
    assert "CORTENSOR_TIMEOUT_MISMATCH" in codes
