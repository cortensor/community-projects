"""Offline tests for record/replay (no model calls, no network)."""

import json
import os
from pathlib import Path

import httpx
import pytest

from miniontest import replay

URL = "https://api.example.test/v1/chat/completions"


def _body(tools: list[str], n_messages: int, text: str = "hi") -> dict:
    return {
        "model": "gpt-4.1-mini",
        "messages": [{"role": "user", "content": text}] * n_messages,
        "tools": [{"type": "function", "function": {"name": t}} for t in tools],
    }


def _reply(content: str) -> dict:
    return {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": content}}],
    }


def _network(content: str) -> httpx.Client:
    """A client whose 'network' is a mock transport."""
    return httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(200, json=_reply(content))
        )
    )


def _no_network() -> httpx.Client:
    def fail(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"network used: {request.url}")

    return httpx.Client(transport=httpx.MockTransport(fail))


def test_fingerprint_names_the_stage_not_the_machine() -> None:
    a = replay.fingerprint(
        json.dumps(_body(["write_test_file", "read_spec"], 4, "C:/me")).encode()
    )
    b = replay.fingerprint(
        json.dumps(_body(["read_spec", "write_test_file"], 4, "/home/x")).encode()
    )
    assert a == b == {"tools": ["read_spec", "write_test_file"], "messages": 4}


def test_scrub_hides_local_paths_and_account_ids() -> None:
    root = "C:\\Users\\someone\\proj"
    text = json.dumps(
        {"p": root + "\\tests\\t.py", "q": "C:/Users/someone/proj/x", "e": "org_ABC123"}
    )
    out = replay.scrub(text, [root])
    assert "someone" not in out and "org_ABC123" not in out
    assert "<project>" in out


def test_record_then_replay_offline(tmp_path: Path) -> None:
    rec = tmp_path / "rec"
    with replay.recording(rec, module="examples/pricing.py", model="gpt-4.1-mini"):
        with _network("first") as c:
            c.post(URL, json=_body(["read_spec", "write_test_file"], 3))
        with _network("second") as c:
            c.post(URL, json=_body(["get_failure", "submit_verdicts"], 4))
    manifest = json.loads((rec / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["module"] == "examples/pricing.py"
    assert [c["tools"] for c in manifest["calls"]] == [
        ["read_spec", "write_test_file"],
        ["get_failure", "submit_verdicts"],
    ]
    with replay.replaying(rec) as state, _no_network() as c:
        r1 = c.post(URL, json=_body(["read_spec", "write_test_file"], 3))
        r2 = c.post(URL, json=_body(["get_failure", "submit_verdicts"], 4))
        assert state.served == 2
    assert r1.json()["choices"][0]["message"]["content"] == "first"
    assert r2.json()["choices"][0]["message"]["content"] == "second"


def test_replay_stops_on_desync_and_on_exhaustion(tmp_path: Path) -> None:
    rec = tmp_path / "rec"
    with replay.recording(rec, module="m.py", model="x"), _network("a") as c:
        c.post(URL, json=_body(["read_spec", "write_test_file"], 3))
    with replay.replaying(rec) as state, _no_network() as c:
        with pytest.raises(replay.ReplayError, match="out of sync"):
            c.post(URL, json=_body(["get_failure", "replace_test_function"], 3))
        assert state.error is not None and "call 1" in state.error
    with replay.replaying(rec), _no_network() as c:
        c.post(URL, json=_body(["read_spec", "write_test_file"], 3))
        with pytest.raises(replay.ReplayError, match="exhausted"):
            c.post(URL, json=_body(["read_spec", "write_test_file"], 3))


def test_replay_blocks_other_requests_and_restores_environment(tmp_path: Path) -> None:
    rec = tmp_path / "rec"
    with replay.recording(rec, module="m.py", model="x"):
        pass
    before = os.environ.get("OPENMINION_HOME")
    original_send = httpx.Client.send
    with replay.replaying(rec) as state, _no_network() as c:
        with pytest.raises(replay.ReplayError, match="blocked"):
            c.get("https://example.test/other")
        home = Path(os.environ["OPENMINION_HOME"])
        config = json.loads(
            (home / ".openminion" / "agents.json").read_text(encoding="utf-8")
        )
        assert config["providers"]["openai"]["model"] == "x"
        assert state.home == home
    assert os.environ.get("OPENMINION_HOME") == before
    assert httpx.Client.send is original_send
