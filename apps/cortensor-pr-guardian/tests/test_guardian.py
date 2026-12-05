"""Deterministic offline tests for Cortensor PR Guardian (zero API keys required)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cortensor_pr_guardian.agent import (
    build_echo_config,
    build_memory_bundle,
    make_approval_callback,
    run_guardian_audit,
)
from cortensor_pr_guardian.tools import (
    audit_secrets_and_hygiene,
    inspect_openminion_usage,
    run_offline_test_suite,
    scan_repo_structure,
    write_readiness_report,
)


def _make_sample_project(tmp_path: Path, *, complete: bool = True) -> Path:
    proj = tmp_path / "sample-app"
    proj.mkdir(parents=True, exist_ok=True)
    (proj / "README.md").write_text("# Sample App\nMIT License\n", encoding="utf-8")
    (proj / ".gitignore").write_text(".venv/\n.env\n", encoding="utf-8")
    (proj / "requirements.txt").write_text("openminion==0.1.25\n", encoding="utf-8")
    (proj / "app.py").write_text(
        "from openminion import Agent, tool\n\n@tool(min_scope='READ_ONLY')\ndef ping() -> str:\n    return 'pong'\n",
        encoding="utf-8",
    )
    tests_dir = proj / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_smoke.py").write_text("def test_ok():\n    assert 1 + 1 == 2\n", encoding="utf-8")

    if complete:
        for doc in ("STATUS.md", "RELEASE.md", "BUILDING_BLOCKS_TESTED.md", "WHAT_WE_LEARNED.md", "LICENSE"):
            (proj / doc).write_text(f"# {doc}\nMIT\n", encoding="utf-8")
    return proj


def test_scan_repo_structure_complete_and_incomplete(tmp_path: Path) -> None:
    complete_proj = _make_sample_project(tmp_path / "c", complete=True)
    res_ok = json.loads(scan_repo_structure(str(complete_proj)))
    assert res_ok["ready"] is True
    assert res_ok["missing_files"] == []
    assert res_ok["has_tests_dir"] is True

    partial_proj = _make_sample_project(tmp_path / "p", complete=False)
    res_missing = json.loads(scan_repo_structure(str(partial_proj)))
    assert res_missing["ready"] is False
    assert "BUILDING_BLOCKS_TESTED.md" in res_missing["missing_files"]
    assert "WHAT_WE_LEARNED.md" in res_missing["missing_files"]


def test_audit_secrets_and_hygiene_detects_leaks(tmp_path: Path) -> None:
    proj = _make_sample_project(tmp_path, complete=True)
    clean_res = json.loads(audit_secrets_and_hygiene(str(proj)))
    assert clean_res["clean"] is True

    # Introduce a synthetic Groq-shaped key and a .env file
    (proj / ".env").write_text("GROQ_API_KEY=dummy\n", encoding="utf-8")
    fake_key = "gsk_" + "a1b2c3d4e5" * 3
    (proj / "leak.py").write_text(f"KEY = '{fake_key}'\n", encoding="utf-8")
    dirty_res = json.loads(audit_secrets_and_hygiene(str(proj)))
    assert dirty_res["clean"] is False
    assert dirty_res["finding_count"] >= 2


def test_inspect_openminion_usage_ast(tmp_path: Path) -> None:
    proj = _make_sample_project(tmp_path, complete=True)
    res = json.loads(inspect_openminion_usage(str(proj)))
    assert res["meaningful_sdk_usage"] is True
    assert "openminion.Agent" in res["imported_symbols"]
    assert "openminion.tool" in res["imported_symbols"]
    assert "requirements.txt" in res["dependency_declared_in"]


def test_run_offline_test_suite_executes_pytest(tmp_path: Path) -> None:
    proj = _make_sample_project(tmp_path, complete=True)
    res = json.loads(run_offline_test_suite(str(proj)))
    assert res["passed"] is True
    assert res["returncode"] == 0


def test_write_readiness_report_writes_markdown(tmp_path: Path) -> None:
    proj = _make_sample_project(tmp_path, complete=True)
    res = json.loads(write_readiness_report(str(proj), "# PR Readiness\nAll green."))
    assert res["written"] is True
    assert (proj / "READINESS_REPORT.md").is_file()

    with pytest.raises(ValueError):
        write_readiness_report(str(proj), "bad ext", filename="report.txt")


def test_memory_bundle_and_approval_callback(tmp_path: Path) -> None:
    bundle = build_memory_bundle(str(tmp_path))
    assert bundle.version == "memory_bundle.v1"
    assert len(bundle.items) == 2

    sink = []
    allow_cb = make_approval_callback(True, sink)
    assert allow_cb(type("Req", (), {"tool_name": "write_readiness_report"})()) == "allow_once"
    assert sink[0].decision == "allow_once"


def test_openminion_echo_runtime_end_to_end(tmp_path: Path) -> None:
    proj = _make_sample_project(tmp_path, complete=True)
    db_path = tmp_path / "state" / "echo_test.db"

    cfg = build_echo_config(db_path)
    assert cfg.default_agent == "pr_guardian"

    out = run_guardian_audit(
        f"Audit {proj} for Cortensor Hackathon #5 readiness.",
        repo_path=str(proj),
        session_id="test-session-01",
        auto_approve_writes=False,
        include_diagnostics=True,
        echo_db_path=db_path,
    )
    assert isinstance(out.text, str) and len(out.text) > 0
    assert out.session_id == "test-session-01"
    assert "registered_agents" in out.diagnostics
    assert "tool_inventory" in out.diagnostics
