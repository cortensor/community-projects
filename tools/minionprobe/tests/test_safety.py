"""Negative tests for filesystem authority, failure reporting and suite validation."""

import io
import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
from openminion import AgentOutputValidationError
from pydantic import ValidationError
from rich.console import Console
from typer.testing import CliRunner

from minionprobe import agent
from minionprobe.cli import _suite, app
from minionprobe.config import load_provider_settings
from minionprobe.inspector import inspect_openminion_project, inspect_sqlite_database
from minionprobe.models import RegressionStep, RegressionSuite
from minionprobe.reporting import render_diagnostic_report
from minionprobe.runner import check_suite
from minionprobe.runtime import (
    ApprovalRecorder,
    JsonlTraceWriter,
    summarize_delta_event,
    validate_outputs,
)
from minionprobe.tools import (
    SingleWrite,
    commit_patch,
    prepare_patch,
    read_tools,
    scratch_write,
)


def test_paths_bound_and_approval_single_use(tmp_path):
    calls = []
    gate = SingleWrite("apply_config_patch", {"proposal_id": "abc"}, lambda: calls.append(1))
    approve = gate.authorize(lambda *_: True)
    assert approve(gate.name, gate.args, "id")
    gate.execute(gate.args)
    with pytest.raises(PermissionError):
        gate.execute(gate.args)
    assert not approve(gate.name, gate.args, "id")
    assert calls == [1]
    gate, write = scratch_write(tmp_path, "probe.py")
    assert not gate.authorize(lambda *_: True)(gate.name, {"filename": "../outside.py"}, "id")
    with pytest.raises(PermissionError):
        write("probe.py")
    assert not list(tmp_path.iterdir())
    for read in read_tools(tmp_path, []):
        assert read.tool_args_model.model_fields == {}
        assert read.tool_decl.min_scope == "READ_ONLY"


def test_drift_and_backup(broken_project_copy):
    proposal = agent.build_default_patch_proposal(inspect_openminion_project(broken_project_copy))
    path = Path(proposal.target_path)
    original = path.read_bytes()
    content = prepare_patch(proposal)
    path.write_bytes(original + b" ")
    with pytest.raises(ValueError, match="changed"):
        commit_patch(proposal, content)
    assert not list(path.parent.glob("*.bak"))
    path.write_bytes(original)
    with pytest.raises(ValueError, match="payload"):
        commit_patch(proposal, b"{}")
    first = commit_patch(proposal, content)
    path.write_bytes(original)
    second = commit_patch(proposal, content)
    assert first != second
    assert first.read_bytes() == second.read_bytes() == original
    assert path.read_bytes() == content


def test_reject_alias_and_preserve_trace(broken_project_copy, tmp_path):
    source = broken_project_copy / ".openminion/agents.json"
    alias = tmp_path / "alias"
    alias.symlink_to(source)
    for out in [source, alias]:
        with pytest.raises(ValueError, match="Unsafe output"):
            validate_outputs(broken_project_copy, out)
    trace = tmp_path / "trace"
    trace.write_text("previous\n")
    writer = JsonlTraceWriter(trace)

    def reject(*_):
        assert writer.events[-1].event_type == "approval.request"
        raise EOFError()

    recorder = ApprovalRecorder(reject, trace=writer)
    assert not recorder("write_repro_script", {"secret": "private"}, "sensitive")
    assert trace.read_text().startswith("previous\n")
    assert "private" not in trace.read_text() and "sensitive" not in trace.read_text()
    assert summarize_delta_event({"phase": "executing", "text": "secret"}) == {"phase": "executing"}


def test_wal_snapshot(tmp_path):
    db = tmp_path / "sample space.db"
    conn = sqlite3.connect(db)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE demo(id INTEGER)")
    assert inspect_sqlite_database(db, db.name).skipped
    conn.close()
    assert inspect_sqlite_database(db, db.name).integrity_ok
    assert list(tmp_path.iterdir()) == [db]


@pytest.mark.parametrize("mode", ["off", "disabled", "log_only"])
def test_mode_and_multi_agent(tmp_path, mode):
    path = tmp_path / "agents.json"
    raw = {
        "agents": {"first": {"provider": "echo"}, "selected": {"provider": "cortensor"}},
        "default_agent": "selected",
        "action_policy": {"mode": mode},
        "providers": {"cortensor": {"timeout_seconds": 120}},
    }
    path.write_text(json.dumps(raw))
    report = inspect_openminion_project(tmp_path)
    assert report.active_provider == "cortensor"
    assert {"ACTION_POLICY_INVALID_MODE", "CORTENSOR_TIMEOUT_MISMATCH"} <= {
        f.code for f in report.findings
    }
    del raw["default_agent"]
    path.write_text(json.dumps(raw))
    assert any(f.code == "CONFIG_SCHEMA_ERROR" for f in inspect_openminion_project(tmp_path).findings)


def test_validation_fallback(monkeypatch, broken_project_copy):
    def fail(*args, **kwargs):
        raise AgentOutputValidationError("not JSON", raw_text="private")

    monkeypatch.setattr(agent.Agent, "run_stream", fail)
    report, output, meta = agent.run_agent_diagnosis(
        managed=SimpleNamespace(runtime=None, settings=SimpleNamespace(timeout_seconds=1)),
        target_project=broken_project_copy,
    )
    stream = io.StringIO()
    render_diagnostic_report(Console(file=stream), report, output, meta)
    assert "Static Fallback" in stream.getvalue()
    assert "Agent Verdict" not in stream.getvalue()
    assert "private" not in str(meta)


def test_suite_defaults_and_schema():
    _, live = _suite(None, False)
    _, mock = _suite(None, True)
    assert len(live.cases) == 4
    with pytest.raises(ValueError, match="Mock fault"):
        check_suite(mock, False)
    assert RegressionStep(prompt="read").approve_writes is False
    for fields in [{"approve_write": True}, {"scratch_file": "../x.py"}, {"approve_writes": "yes"}]:
        with pytest.raises(ValidationError):
            RegressionStep(prompt="read", **fields)
    for cases in [[], [dict(id="empty", title="empty", category="edge_case", steps=[])]]:
        with pytest.raises(ValidationError):
            RegressionSuite(name="broken", cases=cases)


def test_env_precedence(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("MODEL_NAME", raising=False)
    monkeypatch.setenv("MINIONPROBE_PROVIDER", "openai")
    (tmp_path / ".env").write_text("MODEL_NAME=file\n")
    assert load_provider_settings().model == "file"
    monkeypatch.setenv("MODEL_NAME", "shell")
    assert load_provider_settings().model == "shell"
    assert load_provider_settings(model_override="option").model == "option"
    with pytest.raises(ValueError, match="Missing"):
        load_provider_settings(env_file="missing")


def test_cli_fail_closed(tmp_path, broken_project_copy):
    runner = CliRunner()

    def run(path, *extra):
        return runner.invoke(app, ["patch", str(path), "--mock", *extra])

    assert run(tmp_path / "missing").exit_code == 2
    assert run(tmp_path).exit_code == 4
    (tmp_path / "agents.json").write_text("{")
    assert run(tmp_path).exit_code == 3
    assert run(broken_project_copy).exit_code == 2
    cfg = broken_project_copy / ".openminion/agents.json"
    original = cfg.read_bytes()
    assert run(broken_project_copy, "--trace", str(cfg), "--reject").exit_code == 2
    assert cfg.read_bytes() == original
    assert runner.invoke(app, ["demo", "--suite", str(tmp_path / "absent")]).exit_code == 2
