"""Tests for cassette: masking, record/replay round trip, drift detection.

Run with:  python -m unittest discover -s tests -v
No model, no network: a local fake model server plays the upstream role.
"""

from __future__ import annotations

import json
import sys
import threading
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cassette.proxy import start_record, start_replay  # noqa: E402
from cassette.store import Cassette, request_key  # noqa: E402


class FakeModel(BaseHTTPRequestHandler):
    """An Ollama-compatible stand-in that answers with the request's last user text."""

    calls = 0

    def log_message(self, *args):
        pass

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        FakeModel.calls += 1
        last = (body.get("messages") or [{}])[-1].get("content", "")
        payload = {
            "message": {"role": "assistant", "content": f"echo:{last}"},
            "done": True,
        }
        raw = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def chat(url: str, text: str, **extra) -> tuple[int, dict]:
    body = json.dumps({"model": "fake", "messages": [{"role": "user", "content": text}], **extra}).encode()
    req = urllib.request.Request(f"{url}/api/chat", data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


class MaskingTests(unittest.TestCase):
    def test_volatile_ids_do_not_split_the_key(self):
        a = {"messages": [{"role": "system", "content": "run_id=1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d at 2026-12-08T22:41:00+09:00"}]}
        b = {"messages": [{"role": "system", "content": "run_id=ffffffffffffffffffffffffffffffff at 2026-12-09T01:02:03+09:00"}]}
        self.assertEqual(request_key("/api/chat", a), request_key("/api/chat", b))

    def test_different_prompt_changes_the_key(self):
        a = {"messages": [{"role": "user", "content": "triage A-1042"}]}
        b = {"messages": [{"role": "user", "content": "triage A-1043"}]}
        self.assertNotEqual(request_key("/api/chat", a), request_key("/api/chat", b))

    def test_stream_flag_is_ignored(self):
        a = {"messages": [{"role": "user", "content": "hi"}], "stream": True}
        b = {"messages": [{"role": "user", "content": "hi"}], "stream": False}
        self.assertEqual(request_key("/api/chat", a), request_key("/api/chat", b))


class RoundTripTests(unittest.TestCase):
    def setUp(self):
        self.fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeModel)
        self.fake_url = f"http://127.0.0.1:{self.fake.server_address[1]}"
        threading.Thread(target=self.fake.serve_forever, daemon=True).start()
        self.dir = Path("/tmp/cassette-test")
        self.dir.mkdir(parents=True, exist_ok=True)
        for f in self.dir.glob("*.jsonl"):
            f.unlink()

    def tearDown(self):
        self.fake.shutdown()
        self.fake.server_close()

    def test_record_then_replay_returns_the_same_answer(self):
        cassette = Cassette.open(self.dir / "c.jsonl")
        proxy = start_record(cassette, upstream=self.fake_url)
        try:
            status, body = chat(proxy.url, "triage A-1042")
        finally:
            proxy.stop()
        self.assertEqual(status, 200)
        recorded = body["message"]["content"]
        self.assertEqual(len(cassette), 1)

        replay = start_replay(cassette)
        try:
            status2, body2 = chat(replay.url, "triage A-1042")
        finally:
            replay.stop()
        self.assertEqual(status2, 200)
        self.assertEqual(body2["message"]["content"], recorded)
        self.assertEqual(replay.misses, [])

    def test_replay_flags_a_changed_prompt(self):
        cassette = Cassette.open(self.dir / "d.jsonl")
        proxy = start_record(cassette, upstream=self.fake_url)
        try:
            chat(proxy.url, "triage A-1042")
        finally:
            proxy.stop()

        replay = start_replay(cassette, strict=False)
        try:
            status, body = chat(replay.url, "triage A-1043")
        finally:
            replay.stop()
        self.assertEqual(status, 200)  # served the recording...
        self.assertIn("echo:triage A-1042", body["message"]["content"])
        self.assertEqual([m["kind"] for m in replay.misses], ["drift"])  # ...and said so

    def test_strict_replay_refuses_the_unknown_request(self):
        cassette = Cassette.open(self.dir / "e.jsonl")
        proxy = start_record(cassette, upstream=self.fake_url)
        try:
            chat(proxy.url, "triage A-1042")
        finally:
            proxy.stop()

        replay = start_replay(cassette, strict=True)
        try:
            status, body = chat(replay.url, "triage A-1043")
        finally:
            replay.stop()
        self.assertEqual(status, 409)
        self.assertEqual(body["error"], "cassette_miss")

    def test_running_out_of_recorded_calls_is_a_miss(self):
        cassette = Cassette.open(self.dir / "f.jsonl")
        proxy = start_record(cassette, upstream=self.fake_url)
        try:
            chat(proxy.url, "one")
        finally:
            proxy.stop()

        replay = start_replay(cassette, strict=False)
        try:
            first, _ = chat(replay.url, "one")
            second, body = chat(replay.url, "one")
        finally:
            replay.stop()
        self.assertEqual(first, 200)
        self.assertEqual(second, 409)
        self.assertIn("more model calls", body["detail"])


if __name__ == "__main__":
    unittest.main()
