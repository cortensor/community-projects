"""Tests for BriefForge's JSON note memory."""

from briefforge import memory


def test_save_and_recall(tmp_path):
    store = tmp_path / "notes.json"
    memory.save_note(store, "Cortensor nodes", "Nodes run inference.", "https://example.com/a")
    memory.save_note(store, "Unrelated", "Cooking tips.", "https://example.com/b")
    found = memory.recall_notes(store, "cortensor nodes inference")
    assert len(found) == 1
    assert found[0]["title"] == "Cortensor nodes"
    assert found[0]["source_url"] == "https://example.com/a"


def test_recall_ranks_best_match_first(tmp_path):
    store = tmp_path / "notes.json"
    memory.save_note(store, "Memory A", "local-first memory vault")
    memory.save_note(store, "Memory B", "local-first memory vault retriever recorder reasoner")
    found = memory.recall_notes(store, "local-first memory vault retriever recorder reasoner")
    assert found[0]["title"] == "Memory B"


def test_recall_empty_query_returns_nothing(tmp_path):
    store = tmp_path / "notes.json"
    memory.save_note(store, "Something", "content")
    assert memory.recall_notes(store, "") == []


def test_list_notes_newest_first(tmp_path):
    store = tmp_path / "notes.json"
    memory.save_note(store, "First", "one")
    memory.save_note(store, "Second", "two")
    titles = [n["title"] for n in memory.list_notes(store)]
    assert titles == ["Second", "First"]
