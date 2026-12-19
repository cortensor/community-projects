"""A caller that hangs up early is normal on a slow provider. The stub and the relay must
not print a traceback for it: their output is read by people running the demos."""

from __future__ import annotations

import json
import socket
import time

from outlast.testing.relay import Relay
from outlast.testing.stub_model import StubModel, StubReply


def hang_up_early(port: int, path: str) -> None:
    body = json.dumps({"model": "stub-1", "messages": [{"role": "user", "content": "hi"}]}).encode()
    with socket.create_connection(("127.0.0.1", port), timeout=5) as conn:
        conn.sendall(
            f"POST {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(body)}\r\n\r\n".encode() + body
        )
        conn.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b"\x01\x00\x00\x00\x00\x00\x00\x00")  # close with a reset


def test_a_caller_that_hangs_up_leaves_no_traceback(capfd):
    with StubModel(script=lambda body: StubReply(content="x" * 200_000, delay=0.3)) as stub, Relay(stub.url) as relay:
        hang_up_early(stub.port, "/v1/chat/completions")
        hang_up_early(relay.port, "/v1/chat/completions")
        time.sleep(1.0)
    err = capfd.readouterr().err
    assert "Traceback" not in err and "Exception occurred" not in err, err[-800:]
