"""Tests for the local web workbench (shrinkray.web)."""

from __future__ import annotations

import json
import shutil
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from shrinkray.web import WorkbenchContext, create_server, _bundled_fixture_dir, _default_fixture_dir

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "live_run"


def _make_context(tmp_path: Path) -> WorkbenchContext:
    work = tmp_path / "demo"
    policy_dir = work / "data" / "policy"
    policy_dir.mkdir(parents=True)
    shutil.copy2(FIXTURE_DIR / "policy.db", policy_dir / "policy.db")
    shutil.copy2(FIXTURE_DIR / "trace.jsonl", work / "trace.jsonl")
    shutil.copy2(FIXTURE_DIR / "agents.json", work / "agents.json")
    shutil.copy2(FIXTURE_DIR / "candidate.json", work / "candidate.json")
    return WorkbenchContext(
        config_path=work / "agents.json",
        policy_db=policy_dir / "policy.db",
        trace_path=work / "trace.jsonl",
        candidate_path=work / "candidate.json",
        report_md=work / "report.md",
        report_json=work / "report.json",
        analysis_out=work / "analysis.json",
        workspace=tmp_path,
        allow_live_runs=False,
    )


def _request_json(url: str, *, payload: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def test_state_compile_verify_and_publish_gate_roundtrip(tmp_path):
    ctx = _make_context(tmp_path)
    server = create_server(ctx, host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base_url = f"http://127.0.0.1:{port}"
        status, state = _request_json(f"{base_url}/api/state")
        assert status == 200
        assert state["source"] == "demo"
        assert state["scorecard"]["before"]["unblocked"] == 7
        assert state["scorecard"]["after"]["unblocked"] == 4
        assert state["scorecard"]["after"]["deny"] == 3
        assert len(state["invocations"]) == 5
        assert all(inv["args_matched"] for inv in state["invocations"])

        sha = state["diff"]["candidate_sha256"]
        assert sha
        before_bytes = ctx.config_path.read_bytes()

        # Tampered sha rejected with 403
        status, err = _request_json(
            f"{base_url}/api/apply",
            payload={"decision": "approve", "candidate_sha256": "0" * 64},
        )
        assert status == 403
        assert "mismatch" in err["error"]
        assert ctx.config_path.read_bytes() == before_bytes

        # Deny leaves config byte-identical
        status, deny_res = _request_json(
            f"{base_url}/api/apply",
            payload={"decision": "deny", "candidate_sha256": sha},
        )
        assert status == 200
        assert deny_res["outcome"]["callback_fired"] is True
        assert deny_res["outcome"]["denied"] is True
        assert deny_res["outcome"]["written"] is False
        assert deny_res["outcome"]["target_unchanged"] is True
        assert ctx.config_path.read_bytes() == before_bytes

        # Approve writes exact candidate via PublishGate
        status, app_res = _request_json(
            f"{base_url}/api/apply",
            payload={"decision": "approve", "candidate_sha256": sha},
        )
        assert status == 200
        assert app_res["outcome"]["callback_fired"] is True
        assert app_res["outcome"]["approved"] is True
        assert app_res["outcome"]["written"] is True
        assert app_res["outcome"]["target_unchanged"] is False
        assert app_res["state"]["diff"]["already_applied"] is True

        # Reset restores base unhardened config
        status, reset_res = _request_json(f"{base_url}/api/reset-base", payload={})
        assert status == 200
        assert reset_res["reset"] is True
        assert reset_res["state"]["diff"]["already_applied"] is False
        assert reset_res["state"]["scorecard"]["before"]["explicit_rules"] == 0

        # Compile + Verify endpoints work deterministically
        status, comp_res = _request_json(f"{base_url}/api/compile", payload={})
        assert status == 200
        assert comp_res["compiled"] is True
        status, ver_res = _request_json(f"{base_url}/api/verify", payload={})
        assert status == 200
        assert ver_res["verified"] is True
        assert ctx.report_md.exists()
    finally:
        server.shutdown()
        server.server_close()


def test_fixture_fallback_when_demo_missing(tmp_path):
    ctx = WorkbenchContext(
        config_path=tmp_path / "missing" / "agents.json",
        policy_db=tmp_path / "missing" / "policy.db",
        trace_path=tmp_path / "missing" / "trace.jsonl",
        candidate_path=tmp_path / "missing" / "candidate.json",
        report_md=tmp_path / "missing" / "report.md",
        report_json=tmp_path / "missing" / "report.json",
        analysis_out=tmp_path / "missing" / "analysis.json",
        workspace=tmp_path,
        allow_live_runs=False,
    )
    state = ctx.build_state()
    assert state["source"] == "fixture"
    assert state["writable"] is False
    assert state["scorecard"]["after"]["unblocked"] == 4
    with pytest.raises(PermissionError):
        ctx.apply_now(decision="approve", candidate_sha256=state["diff"]["candidate_sha256"])


def _request_bytes(url: str) -> tuple[int, bytes]:
    with urllib.request.urlopen(url, timeout=10) as resp:
        return resp.status, resp.read()


def test_static_shell_and_assets_served(tmp_path):
    ctx = _make_context(tmp_path)
    server = create_server(ctx, host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base_url = f"http://127.0.0.1:{port}"
        status, body = _request_bytes(f"{base_url}/")
        assert status == 200
        assert b"shrinkray" in body
        assert b'<meta name="shrinkray-live" content="1">' in body

        status, body = _request_bytes(f"{base_url}/app.js")
        assert status == 200
        assert b"api/state" in body

        status, body = _request_bytes(f"{base_url}/assets/system.css")
        assert status == 200
        assert b"--font-display" in body
    finally:
        server.shutdown()
        server.server_close()


def test_static_snapshot_matches_workbench_fixture_state():
    snapshot_path = Path(__file__).resolve().parents[1] / "src" / "shrinkray" / "static" / "snapshot.json"
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    assert snapshot["source"] == "static-preview"
    assert snapshot["writable"] is False
    assert snapshot["api_key_ready"] is False
    assert snapshot["invocations"]
    assert snapshot["analysis"]["output"]
    assert snapshot["scorecard"]["after"]["unblocked"] == 4
    assert snapshot["diff"]["text"]

    context = WorkbenchContext(
        config_path=FIXTURE_DIR / "agents.json",
        policy_db=FIXTURE_DIR / "policy.db",
        trace_path=FIXTURE_DIR / "trace.jsonl",
        candidate_path=FIXTURE_DIR / "candidate.json",
        report_md=FIXTURE_DIR / "report.md",
        report_json=FIXTURE_DIR / "report.json",
        analysis_out=Path(__file__).resolve().parents[1] / "docs" / "demo-evidence" / "analysis.json",
        workspace=Path(__file__).resolve().parents[1],
        allow_live_runs=False,
    )
    expected = context.build_state()
    for key in ("invocations", "analysis", "scorecard", "diff"):
        assert snapshot[key] == expected[key]


def test_fixture_dir_falls_back_to_wheel_copy(monkeypatch, tmp_path):
    import shrinkray.web as web

    monkeypatch.setattr(web, "_repo_root", lambda: tmp_path)
    assert _default_fixture_dir() == _bundled_fixture_dir()
    assert (_default_fixture_dir() / "policy.db").exists()
    assert (_default_fixture_dir() / "analysis.json").exists()
