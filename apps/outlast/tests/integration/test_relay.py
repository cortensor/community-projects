"""The counting relay passes requests on unchanged and remembers only what kind they were
and how they went."""

from __future__ import annotations

import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
from openminion import Agent

from outlast.testing.om_home import make_home
from outlast.testing.relay import Relay, Seen
from outlast.testing.stub_model import StubReply, request_kind

CHAT = {"model": "stub-1", "tool_choice": "auto", "messages": [{"role": "user", "content": "hi"}]}


def closed_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_a_request_and_its_reply_pass_through_unchanged(stub, tmp_path):
    stub.script = lambda body: StubReply(content='{"word": "hi"}')
    direct = httpx.post(f"{stub.url}/chat/completions", json=CHAT, timeout=10)
    with Relay(stub.url, log_path=tmp_path / "relay.jsonl") as relay:
        assert relay.url == f"http://127.0.0.1:{relay.port}/v1"  # the same path on both sides
        relay.label = "t1"
        raw = json.dumps(CHAT).encode()
        through = httpx.post(f"{relay.url}/chat/completions", content=raw, timeout=10,
                             headers={"Content-Type": "application/json"})
        assert through.status_code == direct.status_code == 200
        assert through.json()["choices"] == direct.json()["choices"]
        assert stub.requests[-1] == stub.requests[-2] == CHAT
        (seen,) = relay.seen
    assert (seen.label, seen.kind, seen.status, seen.error) == ("t1", "entry", 200, None)
    assert seen.seconds > 0 and seen.bytes_in == len(raw) and seen.bytes_out == len(through.content)
    (line,) = (tmp_path / "relay.jsonl").read_text().splitlines()
    assert Seen(**json.loads(line)) == seen


def test_an_upstream_error_status_is_passed_back_and_recorded(stub):
    stub.script = lambda body: StubReply(status=502, content="bad gateway")
    with Relay(stub.url) as relay:
        reply = httpx.post(f"{relay.url}/chat/completions", json=CHAT, timeout=10)
        assert reply.status_code == 502
        assert (relay.seen[-1].status, relay.seen[-1].error) == (502, None)


def test_no_upstream_is_a_502_from_the_relay_and_recorded_as_no_response():
    with Relay(f"http://127.0.0.1:{closed_port()}/v1") as relay:
        reply = httpx.post(f"{relay.url}/chat/completions", json=CHAT, timeout=10)
        assert reply.status_code == 502
        assert reply.json()["error"] == {"type": "relay", "message": "ConnectError"}
        assert (relay.seen[-1].status, relay.seen[-1].error) == (None, "ConnectError")


class _TwoParts(BaseHTTPRequestHandler):
    """Sends "one", waits half a second, sends "two"."""

    protocol_version = "HTTP/1.1"

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        for part, wait in ((b"one", 0.5), (b"two", 0.0)):
            self.wfile.write(b"%x\r\n%s\r\n" % (len(part), part))
            self.wfile.flush()
            time.sleep(wait)
        self.wfile.write(b"0\r\n\r\n")

    def log_message(self, *args) -> None:
        pass


def test_a_streamed_reply_is_passed_on_as_it_arrives():
    upstream = ThreadingHTTPServer(("127.0.0.1", 0), _TwoParts)
    threading.Thread(target=upstream.serve_forever, daemon=True).start()
    try:
        with Relay(f"http://127.0.0.1:{upstream.server_address[1]}/v1") as relay:
            sent = time.monotonic()
            with httpx.stream("POST", f"{relay.url}/chat/completions", json=CHAT, timeout=10) as reply:
                parts = reply.iter_raw()
                first = next(parts)
                waited = time.monotonic() - sent
                rest = b"".join(parts)
            assert (first, rest) == (b"one", b"two")
            assert waited < 0.3, f"the first part came after {waited:.2f} s: the relay held it back"
            assert reply.headers["content-type"] == "text/event-stream"
            assert relay.seen[-1].kind == "entry" and relay.seen[-1].bytes_out == 6
    finally:
        upstream.shutdown()
        upstream.server_close()


def test_nothing_secret_is_kept(stub, tmp_path):
    stub.script = lambda body: StubReply(content="REPLY-TEXT-789")
    body = {**CHAT, "messages": [{"role": "user", "content": "PRIVATE-TEXT-456"}]}
    with Relay(stub.url, log_path=tmp_path / "relay.jsonl") as relay:
        reply = httpx.post(f"{relay.url}/chat/completions", json=body, timeout=10,
                           headers={"Authorization": "Bearer sk-test-SECRET123"})
        assert "REPLY-TEXT-789" in reply.text
        kept = repr(relay.seen) + repr(vars(relay))
    kept += (tmp_path / "relay.jsonl").read_text()
    for secret in ("SECRET123", "PRIVATE-TEXT-456", "REPLY-TEXT-789"):
        assert secret not in kept


def test_a_request_that_is_not_a_chat_request_is_passed_on_too(stub):
    with Relay(stub.url) as relay:
        direct = httpx.get(f"{stub.url}/models", timeout=10)
        through = httpx.get(f"{relay.url}/models", timeout=10)
        assert (through.status_code, through.content) == (direct.status_code, direct.content)
        assert relay.seen[-1].kind == "other"


def test_a_request_still_on_its_way_when_the_relay_stops_is_recorded_as_unfinished(stub):
    stub.script = lambda body: StubReply(content="late", delay=5.0)
    relay = Relay(stub.url).start()
    errors = []

    def call() -> None:
        try:
            httpx.post(f"{relay.url}/chat/completions", json=CHAT, timeout=10)
        except httpx.HTTPError as exc:
            errors.append(type(exc).__name__)

    caller = threading.Thread(target=call, daemon=True)
    caller.start()
    deadline = time.monotonic() + 5
    while not stub.requests and time.monotonic() < deadline:
        time.sleep(0.01)
    relay.stop()
    (seen,) = relay.seen
    assert (seen.status, seen.error) == (None, "Unfinished")


def test_a_caller_that_gave_up_waiting_is_recorded_as_gone(stub):
    """A turn that times out closes its connection. The upstream may still answer later;
    the request counts as one whose reply never reached the caller."""
    stub.script = lambda body: StubReply(content="too late", delay=1.0)
    with Relay(stub.url) as relay:
        try:
            httpx.post(f"{relay.url}/chat/completions", json=CHAT, timeout=0.3)
        except httpx.TimeoutException:
            pass
        else:
            raise AssertionError("the caller should have timed out")
        deadline = time.monotonic() + 5
        while not relay.seen and time.monotonic() < deadline:
            time.sleep(0.02)
        (seen,) = relay.seen
    assert (seen.status, seen.error, seen.bytes_out) == (200, "ClientGone", 0)
    assert 0.9 < seen.seconds < 3


def test_a_real_agent_turn_works_through_the_relay(stub, tmp_path, monkeypatch):
    stub.script = lambda body: StubReply(content="hi there")
    with Relay(stub.url) as relay:
        for name, value in make_home(tmp_path / "home", base_url=relay.url).items():
            monkeypatch.setenv(name, value)
        with Agent(instructions="Be brief.", session_id=f"relay-{time.time_ns()}") as agent:
            result = agent.run("say hi", timeout_seconds=60)
        assert "hi there" in result.text
        assert relay.seen and all(seen.status == 200 for seen in relay.seen)
        assert [seen.kind for seen in relay.seen] == [request_kind(body) for body in stub.requests]


# ---- the provider's request allowance --------------------------------------------------


class _Still:
    """A clock that stands still, for an allowance that is only read."""

    def now(self) -> float:
        return 5_000.0


def _quota(tmp_path):
    from outlast.testing.quota import Quota

    return Quota(tmp_path / "allowance.log", ((10, 7200.0),), now=_Still().now)


def test_a_model_request_passed_on_counts_against_the_allowance_and_a_list_of_models_does_not(stub, tmp_path):
    quota = _quota(tmp_path)
    with Relay(stub.url, quota=quota) as relay:
        httpx.get(f"{relay.url}/models", timeout=10)
        assert quota.used(7200.0) == 0
        httpx.post(f"{relay.url}/chat/completions", json=CHAT, timeout=10)
        stub.script = lambda body: StubReply(status=502, content="bad gateway")
        httpx.post(f"{relay.url}/chat/completions", json=CHAT, timeout=10)
    assert quota.used(7200.0) == 2  # a request that fails counts too: the Portal counts it


def test_a_refusal_for_the_allowance_holds_every_run_for_as_long_as_the_provider_says(stub, tmp_path):
    quota = _quota(tmp_path)
    stub.script = lambda body: StubReply(status=429, content="session quota reached", headers={"Retry-After": "240"})
    with Relay(stub.url, quota=quota) as relay:
        assert httpx.post(f"{relay.url}/chat/completions", json=CHAT, timeout=10).status_code == 429
    assert quota.wait_seconds(1) == 240.0


def test_a_refusal_that_names_no_time_holds_for_ten_minutes(stub, tmp_path):
    quota = _quota(tmp_path)
    stub.script = lambda body: StubReply(status=429, content="slow down")
    with Relay(stub.url, quota=quota) as relay:
        httpx.post(f"{relay.url}/chat/completions", json=CHAT, timeout=10)
    assert quota.wait_seconds(1) == 600.0
