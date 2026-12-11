"""Worker pieces that need no OpenMinion process."""
import json
import os
import sys
import types
from pathlib import Path

import pytest

from conftest import BASE, HEAD, RUBRIC_DIR
from hallmarked import findings, worker
from hallmarked.worker import FEEDBACK_MAX, SKILL_MESSAGE, build_message, clean_env


def test_clean_env_keeps_only_own_provider_and_home(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENMINION_CONFIG_ROOT", "/elsewhere")
    monkeypatch.setenv("OPENMINION_HOME", "/wrong-home")
    monkeypatch.setenv("OPENMINION_DATA_ROOT", "/data")
    for k in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "CORTENSOR_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.setenv(k, "secret")
    monkeypatch.setenv("UNRELATED_VAR", "kept")

    env = clean_env(tmp_path, "openai")
    assert env["OPENMINION_HOME"] == str(tmp_path)
    assert [k for k in env if k.startswith("OPENMINION_")] == ["OPENMINION_HOME"]
    assert env["OPENAI_API_KEY"] == "secret" and env["UNRELATED_VAR"] == "kept"
    assert not {"ANTHROPIC_API_KEY", "CORTENSOR_API_KEY", "GEMINI_API_KEY"} & set(env)

    portal = clean_env(tmp_path, "cortensor-portal")
    assert portal["CORTENSOR_API_KEY"] == "secret" and "OPENAI_API_KEY" not in portal
    for provider in ("echo", None):
        env = clean_env(tmp_path, provider)
        assert not {"OPENAI_API_KEY", "ANTHROPIC_API_KEY", "CORTENSOR_API_KEY", "GEMINI_API_KEY"} & set(env)
    assert os.environ["OPENMINION_CONFIG_ROOT"] == "/elsewhere"  # caller's env untouched


def test_clean_env_falls_back_without_catalog(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "openminion.modules.llm.setup_catalog", None)  # import fails
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a")
    monkeypatch.setenv("CORTENSOR_API_KEY", "c")
    env = clean_env(tmp_path, "cortensor-portal")
    assert "ANTHROPIC_API_KEY" not in env and env["CORTENSOR_API_KEY"] == "c"


def test_feedback_capped_in_message():
    short = build_message("fix finding 0", None)
    assert short == SKILL_MESSAGE + "\n\nfix finding 0"
    long = build_message("x" * 10_000, None)
    tail = long[len(SKILL_MESSAGE) + 2:]
    assert len(tail) <= FEEDBACK_MAX and tail.endswith("[feedback truncated]")
    assert build_message(None, None) == SKILL_MESSAGE


def test_openminion_version_is_shared():
    assert worker.openminion_version is findings.openminion_version


def test_run_spec_passes_turn_timeout_and_keeps_feedback_out_of_instructions(tmp_path, make_repo, monkeypatch):
    repo, base, head = make_repo(BASE, HEAD)
    seen = {}

    class FakeAgent:
        def __init__(self, instructions, tools, session_id):
            seen["instructions"] = instructions

        def run(self, message, **kw):
            seen["message"], seen["kw"] = message, kw
            return types.SimpleNamespace(text="openminion: {}", run_id="r1", stats={"llm_calls": 1})

        def close(self):
            pass

    import openminion
    monkeypatch.setattr(openminion, "Agent", FakeAgent)
    monkeypatch.setattr(worker, "prepare_home", lambda *a, **k: None)
    monkeypatch.setenv("OPENMINION_HOME", str(tmp_path / "restore-me"))
    spec = {"job_dir": str(tmp_path / "job"), "worker": "w1", "attempt": 2, "provider": "echo", "model": "m",
            "repo_dir": str(repo), "base_sha": base, "head_sha": head, "rubric_dir": str(RUBRIC_DIR),
            "feedback": "FEEDBACK-TEXT", "message_file": None, "turn_timeout_s": 77}
    record = {}
    worker.run_spec(spec, record)
    assert seen["kw"]["timeout_seconds"] == 77
    assert seen["instructions"] == (RUBRIC_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert "FEEDBACK-TEXT" in seen["message"]
    assert record["reply"] == "openminion: {}"


@pytest.mark.slow
def test_prepare_home_writes_step_cap(tmp_path):
    home = tmp_path / "home"
    worker.prepare_home(home, "echo", "m", RUBRIC_DIR, max_steps=9)
    cfg = json.loads((home / ".openminion" / "agents.json").read_text())
    assert cfg["runtime"]["agent_loop_max_steps"] == 9
    worker.prepare_home(home, "echo", "m", RUBRIC_DIR)  # no max_steps: left as it is
    cfg = json.loads((home / ".openminion" / "agents.json").read_text())
    assert cfg["runtime"]["agent_loop_max_steps"] == 9
