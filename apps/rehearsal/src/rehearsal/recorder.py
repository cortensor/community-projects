"""A small local stand-in for the model endpoint.

OpenMinion talks to it as if it were the provider. In live mode it forwards each call to the real
OpenAI-compatible provider and keeps a copy; in replay mode it answers from an earlier recording.
Either way Rehearsal sees exactly what the agent sent and what came back, which the OpenMinion SDK
does not expose (it reports that a skill choice happened, not which skill was chosen).

The real API key never enters OpenMinion's config or the recording: OpenMinion gets a random per-run
local key, and the real Authorization header is added here, on the way out. In live mode a request
without that local key is refused, so no other program on the machine can spend the real key.
"""

from __future__ import annotations

import json
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

import httpx

RECORDING_VERSION = 1
_RETRY_STATUSES = {408, 409, 425, 429, 500, 502, 503, 504}


def _system_text(body: dict[str, Any]) -> str:
    for m in body.get("messages") or []:
        if m.get("role") == "system":
            c = m.get("content")
            return c if isinstance(c, str) else json.dumps(c)
    return ""


def call_signature(body: dict[str, Any]) -> str:
    """A stable label for the kind of call (selector, act, classifier...), used to match replays."""
    sys_text = re.sub(r"\s+", " ", _system_text(body))[:120]
    return f"{sys_text}|tools={len(body.get('tools') or [])}"


def _sse(payload: dict[str, Any]) -> bytes:
    """Turn a non-streamed chat completion into a minimal SSE stream."""
    choice = (payload.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    delta: dict[str, Any] = {"role": "assistant", "content": msg.get("content") or ""}
    if msg.get("tool_calls"):
        delta["tool_calls"] = [dict(tc, index=i) for i, tc in enumerate(msg["tool_calls"])]
    first = {"id": payload.get("id", "rehearsal"), "object": "chat.completion.chunk", "model": payload.get("model"),
             "choices": [{"index": 0, "delta": delta, "finish_reason": None}]}
    last = {"id": payload.get("id", "rehearsal"), "object": "chat.completion.chunk", "model": payload.get("model"),
            "choices": [{"index": 0, "delta": {}, "finish_reason": choice.get("finish_reason") or "stop"}],
            "usage": payload.get("usage")}
    return f"data: {json.dumps(first)}\n\ndata: {json.dumps(last)}\n\ndata: [DONE]\n\n".encode()


class Recorder:
    def __init__(
        self,
        *,
        upstream_base_url: str | None = None,
        api_key: str | None = None,
        extra_headers: dict[str, str] | None = None,
        replay: list[dict[str, Any]] | None = None,
        responder: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
        timeout_seconds: float = 240.0,
        max_attempts: int = 8,
        pace_seconds: float = 0.0,
        budget_seconds: float = 200.0,
        local_key: str | None = None,
    ) -> None:
        """`budget_seconds`: the longest one forwarded call may take, pacing and retries included. It stays
        below OpenMinion's request timeout (workspace.REQUEST_TIMEOUT_SECONDS), so a provider's error is
        handed back instead of OpenMinion giving up and re-sending while the recorder still retries.
        `local_key`: what OpenMinion must send as its API key (give it to the Workspace); random by default."""
        if replay is None and responder is None and not upstream_base_url:
            raise ValueError("live mode needs an upstream base URL")
        self.upstream = (upstream_base_url or "").rstrip("/")
        self.local_key = local_key or secrets.token_urlsafe(24)
        self.replay_mismatches = 0   # replay: calls answered by position because no recorded call of that kind was left
        self._api_key = api_key or ""
        self._headers = dict(extra_headers or {})
        self._responder = responder
        self.mode = "stub" if responder is not None else "replay" if replay is not None else "live"
        self._timeout = timeout_seconds
        self._max_attempts = max_attempts
        self._budget = budget_seconds
        self._pace = pace_seconds
        self._pace_lock = threading.Lock()
        self._last_upstream = 0.0
        self._waited = threading.local()  # seconds spent pacing or backing off, per thread
        self._lock = threading.Lock()
        self._lane = "setup"
        self._seq = 0
        self.exchanges: list[dict[str, Any]] = []
        self._replay_pool: dict[str, list[dict[str, Any]]] = {}
        for ex in replay or []:
            self._replay_pool.setdefault(ex["lane"], []).append(ex)
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._client = httpx.Client(timeout=timeout_seconds) if self.mode == "live" else None

    # ---- lifecycle -------------------------------------------------------------------------
    def start(self) -> str:
        recorder = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args: Any) -> None:  # keep the terminal clean
                pass

            def do_GET(self) -> None:
                recorder._handle(self, None)

            def do_POST(self) -> None:
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n) if n else b""
                recorder._handle(self, raw)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, name="rehearsal-recorder", daemon=True)
        self._thread.start()
        return f"http://127.0.0.1:{self._server.server_address[1]}/v1"

    def stop(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._client:
            self._client.close()

    def __enter__(self) -> "Recorder":
        self.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.stop()

    # ---- lanes -----------------------------------------------------------------------------
    @property
    def lane(self) -> str:
        with self._lock:
            return self._lane

    @lane.setter
    def lane(self, value: str) -> None:
        with self._lock:
            self._lane = value

    def lane_exchanges(self, lane: str) -> list[dict[str, Any]]:
        with self._lock:
            return [e for e in self.exchanges if e["lane"] == lane]

    def unused_replay(self) -> dict[str, int]:
        with self._lock:
            return {lane: len(items) for lane, items in self._replay_pool.items() if items}

    # ---- persistence -----------------------------------------------------------------------
    def save(self, path: str | Path, *, meta: dict[str, Any] | None = None,
             aliases: dict[str, str] | None = None) -> None:
        """Write the recording. `aliases` maps local paths to placeholders (longest first), so a recording
        can be shared without the machine's username or folder names."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        ordered = sorted((aliases or {}).items(), key=lambda kv: -len(kv[0]))
        # A path appears in the JSON as JSON writes it (backslashes doubled), so scrub that form too; and keep
        # non-ASCII as is, or a user name like "José" would hide behind é escapes and slip through.
        forms = [(form, placeholder) for real, placeholder in ordered
                 for form in dict.fromkeys((real, json.dumps(real, ensure_ascii=False)[1:-1]))]
        with path.open("w", encoding="utf-8") as f:
            f.write(json.dumps({"rehearsal_recording": RECORDING_VERSION, "meta": meta or {}}) + "\n")
            for ex in self.exchanges:
                line = json.dumps(ex, ensure_ascii=False)
                for form, placeholder in forms:
                    line = line.replace(form, placeholder)
                f.write(line + "\n")

    @staticmethod
    def load(path: str | Path, *, restore: dict[str, str] | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """Read a recording; `restore` maps placeholders back to this machine's paths (e.g. the new sandbox)."""
        text = Path(path).read_text(encoding="utf-8")
        for placeholder, real in (restore or {}).items():
            text = text.replace(placeholder, json.dumps(real)[1:-1])
        lines = text.splitlines()
        head = json.loads(lines[0]) if lines else {}
        if head.get("rehearsal_recording") != RECORDING_VERSION:
            raise ValueError(f"{path} is not a Rehearsal recording (version {RECORDING_VERSION})")
        return head.get("meta") or {}, [json.loads(l) for l in lines[1:] if l.strip()]

    # ---- request handling ------------------------------------------------------------------
    def _reply(self, h: BaseHTTPRequestHandler, status: int, payload: Any, *, sse: bool = False) -> None:
        data = _sse(payload) if sse and status == 200 else json.dumps(payload).encode()
        h.send_response(status)
        h.send_header("Content-Type", "text/event-stream" if sse and status == 200 else "application/json")
        h.send_header("Content-Length", str(len(data)))
        h.end_headers()
        h.wfile.write(data)

    def _handle(self, h: BaseHTTPRequestHandler, raw: bytes | None) -> None:
        path = h.path
        if self.mode == "live" and not secrets.compare_digest(h.headers.get("Authorization") or "",
                                                               f"Bearer {self.local_key}"):
            self._reply(h, 401, {"error": {"message": "rehearsal recorder: wrong or missing local key"}})
            return
        if raw is None:  # GET (model list, health)
            if self.mode != "live":
                self._reply(h, 200, {"object": "list", "data": [{"id": "replay", "object": "model"}]})
                return
            status, payload, _ = self._forward("GET", path, None)
            self._reply(h, status, payload)
            return
        try:
            body = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            self._reply(h, 400, {"error": {"message": "rehearsal recorder: request body is not JSON"}})
            return
        wants_stream = bool(body.get("stream"))
        with self._lock:
            lane = self._lane
            self._seq += 1
            seq = self._seq
        started = time.monotonic()
        if self.mode == "stub":
            assert self._responder is not None
            status, payload, attempts = 200, self._responder(body), 0
        elif self.mode == "replay":
            status, payload, attempts = self._replay(lane, body)
        else:
            upstream_body = dict(body, stream=False)
            upstream_body.pop("stream_options", None)
            status, payload, attempts = self._forward("POST", path, upstream_body)
        record = {
            "lane": lane,
            "seq": seq,
            "path": path,
            "signature": call_signature(body),
            "request": body,
            "status": status,
            "response": payload,
            "latency_ms": int((time.monotonic() - started) * 1000),
            "attempts": attempts,
            "retries": list(getattr(self._waited, "retries", None) or []) if self.mode == "live" else [],
            "mode": self.mode,
        }
        with self._lock:
            self.exchanges.append(record)
        self._reply(h, status, payload, sse=wants_stream)

    def _replay(self, lane: str, body: dict[str, Any]) -> tuple[int, Any, int]:
        sig = call_signature(body)
        with self._lock:
            pool = self._replay_pool.get(lane) or []
            pick = next((i for i, ex in enumerate(pool) if ex.get("signature") == sig), None)
            if pick is None and pool:
                pick = 0
                self.replay_mismatches += 1
            if pick is None:
                return 409, {"error": {"message": f"rehearsal replay: no recorded response left for lane {lane!r}"}}, 0
            ex = pool.pop(pick)
        return int(ex.get("status") or 200), ex.get("response"), 0

    def send(self, body: dict[str, Any]) -> tuple[int, Any, int, float]:
        """Send one chat completion straight to the provider, with the same key, pacing and retries.
        Used by `rehearse ping`; not recorded. Returns (status, payload, attempts, seconds)."""
        if self.mode != "live":
            raise RuntimeError("send() needs a live recorder")
        body = dict(body, stream=False)
        body.pop("stream_options", None)
        started = time.monotonic()
        status, payload, attempts = self._forward("POST", "/v1/chat/completions", body)
        return status, payload, attempts, max(0.0, time.monotonic() - started - getattr(self._waited, "seconds", 0.0))

    def _forward(self, method: str, path: str, body: dict[str, Any] | None) -> tuple[int, Any, int]:
        suffix = path[3:] if path.startswith("/v1") else path
        url = f"{self.upstream}{suffix}"
        headers = {"Content-Type": "application/json", **self._headers}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        assert self._client is not None
        last: tuple[int, Any] = (502, {"error": {"message": "rehearsal recorder: upstream not reached"}})
        self._waited.seconds = 0.0
        self._waited.retries = []
        started = time.monotonic()
        attempt = 0
        for attempt in range(1, self._max_attempts + 1):
            if self._pace:
                with self._pace_lock:  # one upstream call per pace window, across threads
                    wait = self._last_upstream + self._pace - time.monotonic()
                    if wait > 0:
                        time.sleep(wait)
                        self._waited.seconds += wait
                    self._last_upstream = time.monotonic()
            try:
                resp = self._client.request(method, url, headers=headers, json=body)
            except httpx.HTTPError as exc:
                last = (502, {"error": {"message": f"rehearsal recorder: {type(exc).__name__}: {exc}"}})
                backoff = min(2 ** attempt, 20)
                if time.monotonic() - started + backoff > self._budget:
                    break
                self._waited.retries.append({"attempt": attempt, "status": 502, "error": type(exc).__name__, "waited": backoff})
                time.sleep(backoff)
                self._waited.seconds += backoff
                continue
            try:
                payload: Any = resp.json()
            except ValueError:
                payload = {"error": {"message": resp.text[:2000]}}
            last = (resp.status_code, payload)
            if resp.status_code not in _RETRY_STATUSES or attempt == self._max_attempts:
                return resp.status_code, payload, attempt
            wait = resp.headers.get("retry-after")
            try:
                delay = float(wait) if wait else float(2 ** attempt)
            except ValueError:
                delay = float(2 ** attempt)
            backoff = min(max(delay, 1.0), 60.0)
            if time.monotonic() - started + backoff > self._budget:
                return resp.status_code, payload, attempt   # hand the error back before OpenMinion gives up
            message = payload.get("error", {}).get("message") if isinstance(payload, dict) and isinstance(payload.get("error"), dict) else None
            self._waited.retries.append({"attempt": attempt, "status": resp.status_code,
                                         "error": str(message or "")[:160], "waited": backoff})
            time.sleep(backoff)
            self._waited.seconds += backoff
        return last[0], last[1], attempt
