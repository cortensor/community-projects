"""Tests for the agent's tools called directly (no model needed)."""

import json

from briefforge import agent as agent_module


def test_save_and_recall_notes_tools(tmp_path):
    agent_module.configure(data_dir=tmp_path / "data", briefs_dir=tmp_path / "briefs")
    saved = json.loads(
        agent_module.save_note("Topic A", "Evidence text.", "https://example.com/a")
    )
    assert saved["saved"] is True
    recalled = json.loads(agent_module.recall_notes("topic evidence"))
    assert len(recalled["notes"]) == 1
    assert recalled["notes"][0]["title"] == "Topic A"


def test_finalize_brief_writes_markdown(tmp_path):
    agent_module.configure(data_dir=tmp_path / "data", briefs_dir=tmp_path / "briefs")
    result = json.loads(
        agent_module.finalize_brief("# Brief\n\nContent here.", "My Topic.md")
    )
    path = result["written"]
    assert path.endswith("my-topic.md")
    assert "Content here." in open(path, encoding="utf-8").read()


def test_approval_callback_auto_approve(monkeypatch):
    monkeypatch.setenv("BRIEFFORGE_AUTO_APPROVE", "1")
    assert agent_module.approval_callback("save_note", {}, "id-1") is True
    assert agent_module.approval_callback("finalize_brief", {}, "id-2") is True


def test_approval_callback_save_note_free(monkeypatch):
    monkeypatch.delenv("BRIEFFORGE_AUTO_APPROVE", raising=False)
    assert agent_module.approval_callback("save_note", {}, "id-3") is True
