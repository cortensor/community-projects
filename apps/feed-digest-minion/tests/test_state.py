"""Offline tests for the seen-item state store."""

from digest_minion.state import SeenState


def test_filter_new_and_mark_seen_roundtrip(tmp_path):
    path = str(tmp_path / "state.json")
    state = SeenState()
    assert state.filter_new("https://f", ["a", "b"]) == ["a", "b"]
    state.mark_seen("https://f", ["a"])
    assert state.filter_new("https://f", ["a", "b"]) == ["b"]
    state.touch_run()
    state.save(path)

    reloaded = SeenState.load(path)
    assert reloaded.filter_new("https://f", ["a", "b"]) == ["b"]
    assert reloaded.last_run != ""


def test_missing_file_loads_empty(tmp_path):
    state = SeenState.load(str(tmp_path / "nope.json"))
    assert state.seen == {}
    assert state.last_run == ""


def test_mark_seen_dedupes_and_caps():
    state = SeenState()
    state.mark_seen("https://f", ["x", "x", "y"])
    assert state.seen["https://f"] == ["x", "y"]
