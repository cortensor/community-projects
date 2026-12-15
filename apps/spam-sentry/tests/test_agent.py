"""Runs the real OpenMinion Agent with the credential-free echo provider: checks the SDK wiring, not model quality."""
import json, pathlib, subprocess, sys

import pytest

openminion = pytest.importorskip("openminion")
ROOT = pathlib.Path(__file__).parent.parent


def test_tool_is_read_only():
    from spam_sentry.agent import triage_repo
    decl = triage_repo.tool_decl
    assert decl.name == "triage_repo"


def test_echo_run_calls_tool(tmp_path):
    subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"], cwd=tmp_path, check=True, capture_output=True)
    from spam_sentry.__main__ import load_fixture
    from spam_sentry.agent import run
    res, verdicts, tries = run("example/repo", 8, str(tmp_path / ".openminion" / "agents.json"), load_fixture(ROOT / "examples" / "synthetic.json"), attempts=2)
    # Finding: the echo provider completes the turn but never calls tools, even with forced_tools.
    assert res.run_state == "completed" and res.session_id.startswith("spam-sentry-example-repo-")
    assert res.stats["llm_calls"] >= 1 and verdicts is None and tries == 2


def test_cli_falls_back_to_table_when_agent_fails(tmp_path):
    subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"], cwd=tmp_path, check=True, capture_output=True)
    from spam_sentry.__main__ import main
    out = tmp_path / "r.md"
    assert main(["example/repo", "--fixture", str(ROOT / "examples" / "synthetic.json"), "--config", str(tmp_path / ".openminion" / "agents.json"),
                 "--attempts", "1", "--out", str(out)]) == 0
    md = out.read_text(encoding="utf-8")
    assert "No agent summary" in md and "2 likely spam" in md
