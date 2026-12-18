import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from typer.testing import CliRunner

from rehearsal.cli import app
from rehearsal.ping import ping
from rehearsal.providers import Target
from rehearsal.recorder import Recorder
from rehearsal.stub import StubModel, pick_first


@pytest.mark.slow
def test_ping_sends_every_kind_of_openminion_request() -> None:
    provider = Recorder(responder=StubModel(pick_first))  # stands in for Cerebras
    url = provider.start()
    try:
        results = ping(Target("custom", url, "stub-model", "k"))
    finally:
        provider.stop()
    kinds = [r.kind for r in results]
    assert kinds[0] == "one-line request"
    assert "skill picker" in kinds and any(k.startswith("answer turn (skill + ") for k in kinds)
    assert all(r.ok for r in results)
    sent = [e["request"]["model"] for e in provider.exchanges]
    assert set(sent) == {"stub-model"} and len(sent) == len(results)


class _RejectEveryKey(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        body = json.dumps({"error": {"message": "Wrong API Key"}}).encode()
        self.send_response(401)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:
        pass


def test_ping_explains_a_rejected_key(monkeypatch) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _RejectEveryKey)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        monkeypatch.setenv("REHEARSAL_API_KEY", "bad-key")
        base = f"http://127.0.0.1:{server.server_address[1]}/v1"
        result = CliRunner().invoke(app, ["ping", "--provider", "custom", "--base-url", base, "--model", "m", "--no-shapes"])
    finally:
        server.shutdown()
        server.server_close()
    assert result.exit_code == 1
    assert "rejected" in result.output and "Wrong" in result.output
    assert "bad-key" not in result.output  # the key itself is never printed
