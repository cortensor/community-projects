"""A counting relay between OpenMinion and a model provider.

Every request is passed on to the upstream unchanged and the reply is passed back as it
arrives. The relay remembers one line per request: when it came, the caller's label, what
kind of request it was, the status or the error class, how long it took, and how many
bytes went each way. It keeps no request text, no reply text and no headers, so a key that
travels through it is never written anywhere.

Given a `quota` (the provider's request allowance), it also notes every model request it
passes on, and when the provider refuses one with 429 it holds the allowance for as long
as the provider says, so that a run can pace itself.

It listens on 127.0.0.1 only. Point an OpenMinion provider's base URL at `relay.url`.
"""

from __future__ import annotations

import json
import select
import socket
import threading
import time
from dataclasses import asdict, dataclass
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import httpx

from outlast.testing.quota import Quota
from outlast.testing.stub_model import QuietServer, request_kind

HOLD = 600.0  # seconds to send nothing after a 429 that names no time

# Headers that describe one hop, not the message. The body is re-framed on each side.
_HOP = frozenset({
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers",
    "transfer-encoding", "upgrade", "host", "content-length",
})


@dataclass(frozen=True)
class Seen:
    at: float            # time.time() when the request arrived
    label: str           # the relay's label at that moment
    kind: str            # entry | freshness_classify | fact_extraction | other
    status: int | None   # the upstream's HTTP status; None when no response came
    error: str | None    # why the reply did not arrive, or did not arrive whole; else None
    seconds: float       # until the last byte was passed on, or until it failed
    bytes_in: int        # request body
    bytes_out: int       # reply body passed back


def _kind(path: str, body: bytes) -> str:
    if not path.split("?", 1)[0].endswith("/chat/completions"):
        return "other"
    try:
        parsed = json.loads(body)
    except ValueError:
        return "other"
    return request_kind(parsed) if isinstance(parsed, dict) else "other"


def _retry_after(value: str | None) -> float | None:
    """The seconds a Retry-After header names, when it names seconds."""
    try:
        seconds = float(value) if value is not None else None
    except ValueError:
        return None
    return seconds if seconds is not None and seconds >= 0 else None


def _client_gone(connection: socket.socket) -> bool:
    """True if the caller has closed its side (it gave up waiting)."""
    try:
        readable, _, _ = select.select([connection], [], [], 0)
        return bool(readable) and connection.recv(1, socket.MSG_PEEK) == b""
    except (OSError, ValueError):
        return True


class Relay:
    def __init__(self, upstream: str, *, log_path: str | Path | None = None, port: int = 0,
                 timeout: float = 900.0, quota: Quota | None = None) -> None:
        """`upstream` is the provider's base URL. `timeout` is how long the relay itself
        waits for the upstream between bytes, in seconds. `quota` is the provider's
        request allowance, if it has one."""
        target = httpx.URL(upstream)
        self.quota = quota
        self._origin = f"{target.scheme}://{target.netloc.decode('ascii')}"
        self.label = ""
        self.seen: list[Seen] = []
        self._log_path = Path(log_path) if log_path is not None else None
        self._lock = threading.Lock()
        self._open: dict[int, tuple[float, float, str, str, int]] = {}  # id -> at, began, label, kind, bytes_in
        self._next = 0
        self._client = httpx.Client(timeout=httpx.Timeout(timeout, connect=10.0), follow_redirects=False)
        self._server = QuietServer(("127.0.0.1", port), self._handler())
        self.port: int = self._server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}{target.path.rstrip('/')}"
        self._thread: threading.Thread | None = None

    # ---- life cycle ----------------------------------------------------------------------

    def start(self) -> Relay:
        self._thread = threading.Thread(target=self._server.serve_forever, name="relay", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        """Stop listening. A request still on its way is recorded as "Unfinished"."""
        self._server.shutdown()
        self._server.server_close()
        with self._lock:
            waiting = list(self._open)
        for token in waiting:
            self._end(token, None, "Unfinished", 0)
        self._client.close()

    def __enter__(self) -> Relay:
        return self.start()

    def __exit__(self, *exc: object) -> None:
        self.stop()

    # ---- the record ----------------------------------------------------------------------

    def _begin(self, kind: str, bytes_in: int) -> int:
        with self._lock:
            self._next += 1
            self._open[self._next] = (time.time(), time.monotonic(), self.label, kind, bytes_in)
            return self._next

    def _end(self, token: int, status: int | None, error: str | None, bytes_out: int) -> None:
        """Write the request's line. The first call for a request wins."""
        with self._lock:
            opened = self._open.pop(token, None)
            if opened is None:
                return
            at, began, label, kind, bytes_in = opened
            seen = Seen(at=at, label=label, kind=kind, status=status, error=error,
                        seconds=round(time.monotonic() - began, 4), bytes_in=bytes_in, bytes_out=bytes_out)
            self.seen.append(seen)
            if self._log_path is not None:
                with self._log_path.open("a") as log:
                    log.write(json.dumps(asdict(seen)) + "\n")

    # ---- passing requests on -------------------------------------------------------------

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        relay = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args: object) -> None:
                pass

            def _refuse(self, code: int, message: str) -> None:
                raw = json.dumps({"error": {"type": "relay", "message": message}}).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _pass(self) -> None:
                length = self.headers.get("Content-Length")
                if length is None and self.command == "POST":
                    self.close_connection = True
                    self._refuse(411, "a request body needs a Content-Length")
                    return
                body = self.rfile.read(int(length)) if length else b""
                kind = _kind(self.path, body)
                token = relay._begin(kind, len(body))
                if relay.quota is not None and kind != "other":
                    relay.quota.note()  # answered or not, the provider counts it
                headers = [(name, value) for name, value in self.headers.items() if name.lower() not in _HOP]
                status: int | None = None
                passed = 0
                try:
                    with relay._client.stream(self.command, relay._origin + self.path, content=body,
                                              headers=headers) as upstream:
                        status = upstream.status_code
                        if status == 429 and relay.quota is not None:
                            waits = _retry_after(upstream.headers.get("retry-after"))
                            relay.quota.hold(HOLD if waits is None else waits)
                        if _client_gone(self.connection):
                            raise BrokenPipeError
                        self.send_response_only(status)
                        for name, value in upstream.headers.multi_items():
                            if name.lower() not in _HOP:
                                self.send_header(name, value)
                        self.send_header("Transfer-Encoding", "chunked")
                        self.end_headers()
                        for chunk in upstream.iter_raw():
                            if chunk:
                                self.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
                                self.wfile.flush()
                                passed += len(chunk)
                    relay._end(token, status, None, passed)  # before the last write: the caller
                    self.wfile.write(b"0\r\n\r\n")            # has the whole reply only after it
                except OSError:  # the caller went away
                    self.close_connection = True
                    relay._end(token, status, "ClientGone", passed)
                except Exception as exc:  # the upstream did not answer, or not to the end
                    self.close_connection = True
                    relay._end(token, status, type(exc).__name__, passed)
                    if status is None:
                        try:
                            self._refuse(502, type(exc).__name__)
                        except OSError:
                            pass

            do_GET = _pass
            do_POST = _pass

        return Handler
