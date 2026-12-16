"""Hardened stdlib HTTP server transport for Promise Ledger v2 (localhost-only)."""

from __future__ import annotations

import ipaddress
import json
import os
import secrets
import sqlite3
import sys
import threading
import uuid
import webbrowser
from datetime import date
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from promise_ledger.jobs import ApprovalBroker, JobRunner, UserFacingError, WebAppContext
from promise_ledger.notes import NoteFormatError
from promise_ledger.web_api import (
    ensure_seeded,
    get_note_payload,
    get_state_payload,
    preview_gate,
    reset_ledger_state,
    start_job_request,
)

_STATIC_DIR = Path(__file__).resolve().parent / "static"
_STATIC_TYPES: dict[str, str] = {
    "styles.css": "text/css; charset=utf-8",
    "app.js": "application/javascript; charset=utf-8",
}
_MAX_BODY_BYTES = 1_048_576
_CSP_HEADER = (
    "default-src 'none'; script-src 'self'; style-src 'self'; "
    "img-src 'self' data:; connect-src 'self'; base-uri 'none'; "
    "form-action 'none'; frame-ancestors 'none'"
)


class _LocalThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"


def _is_loopback_host(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


def _allowed_host_header(host_header: str, bound_port: int, allow_portless: bool) -> bool:
    raw = host_header.strip().lower()
    if not raw:
        return False
    allowed = {
        f"127.0.0.1:{bound_port}",
        f"localhost:{bound_port}",
        f"[::1]:{bound_port}",
    }
    if raw in allowed:
        return True
    host_only = raw.split(":", 1)[0]
    if allow_portless and host_only.endswith(".localhost"):
        return True
    return False


def _origin_matches(origin: str, bound_port: int, allow_portless: bool) -> bool:
    try:
        parsed = urlparse(origin)
    except ValueError:
        return False
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return False
    return _allowed_host_header(parsed.netloc, bound_port, allow_portless)


def create_server(
    ctx: WebAppContext,
    *,
    host: str = "127.0.0.1",
    port: int | None = None,
) -> ThreadingHTTPServer:
    """Create a loopback-only HTTP server with CSRF/Host/Origin/CSP middleware."""
    if not _is_loopback_host(host):
        raise ValueError(f"Refusing non-loopback UI bind address: {host!r}")

    env_port = (os.environ.get("PORT") or "").strip()
    if port is None:
        resolved_port = int(env_port) if env_port else 8741
    else:
        resolved_port = port
    allow_portless = bool(env_port)

    ensure_seeded(ctx)
    session_token = secrets.token_urlsafe(32)
    runner = JobRunner()
    broker = ApprovalBroker(runner)

    class _Handler(BaseHTTPRequestHandler):
        timeout = 10

        def version_string(self) -> str:
            return "PromiseLedger"

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_security_headers(self) -> None:
            self.send_header("Content-Security-Policy", _CSP_HEADER)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Cache-Control", "no-store")

        def _send_bytes(
            self,
            status: HTTPStatus,
            content_type: str,
            payload: bytes,
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self._send_security_headers()
            self.end_headers()
            self.wfile.write(payload)

        def _send_error_json(self, status: HTTPStatus, code: str, message: str) -> None:
            self.close_connection = True
            if not getattr(self, "_body_consumed", False):
                te = str(self.headers.get("Transfer-Encoding") or "").lower()
                try:
                    length = int(self.headers.get("Content-Length") or "0")
                except ValueError:
                    length = 0
                if "chunked" not in te and 0 < length <= 4096:
                    try:
                        self.connection.settimeout(0.05)
                        self.rfile.read(length)
                    except OSError:
                        pass
                    finally:
                        self.connection.settimeout(self.timeout)
                    self._body_consumed = True
            err_id = uuid.uuid4().hex[:8]
            body = json.dumps(
                {"error": {"code": code, "message": message, "error_id": err_id}},
                ensure_ascii=False,
            ).encode("utf-8")
            self._send_bytes(status, "application/json; charset=utf-8", body)

        def _send_json(self, status: HTTPStatus, data: Any) -> None:
            raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self._send_bytes(status, "application/json; charset=utf-8", raw)

        def _bound_port(self) -> int:
            return int(self.server.server_address[1])

        def _check_request_guards(self, *, is_post: bool) -> bool:
            host_hdr = str(self.headers.get("Host") or "")
            bound_port = self._bound_port()
            if not _allowed_host_header(host_hdr, bound_port, allow_portless):
                self._send_error_json(
                    HTTPStatus.MISDIRECTED_REQUEST,
                    "invalid_host",
                    "Host header rejected.",
                )
                return False

            if is_post:
                te = str(self.headers.get("Transfer-Encoding") or "").lower()
                if "chunked" in te:
                    self._send_error_json(
                        HTTPStatus.LENGTH_REQUIRED,
                        "chunked_rejected",
                        "Chunked encoding is not supported.",
                    )
                    return False

                ct = str(self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
                if ct != "application/json":
                    self._send_error_json(
                        HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                        "unsupported_media_type",
                        "Content-Type must be application/json.",
                    )
                    return False

                origin = str(self.headers.get("Origin") or "").strip()
                if origin and not _origin_matches(origin, bound_port, allow_portless):
                    self._send_error_json(
                        HTTPStatus.FORBIDDEN,
                        "origin_forbidden",
                        "Cross-origin requests are forbidden.",
                    )
                    return False

                sec_site = str(self.headers.get("Sec-Fetch-Site") or "").strip().lower()
                if sec_site and sec_site not in {"same-origin", "none"}:
                    self._send_error_json(
                        HTTPStatus.FORBIDDEN,
                        "fetch_site_forbidden",
                        "Cross-site requests are forbidden.",
                    )
                    return False

                tok = str(self.headers.get("X-PL-Token") or "")
                if not secrets.compare_digest(tok, session_token):
                    self._send_error_json(
                        HTTPStatus.FORBIDDEN,
                        "invalid_token",
                        "Missing or invalid X-PL-Token.",
                    )
                    return False

            return True

        def _read_json(self) -> dict[str, Any]:
            raw_len = self.headers.get("Content-Length", "0")
            try:
                length = int(raw_len)
            except ValueError as exc:
                raise UserFacingError(
                    "invalid_content_length",
                    "Invalid Content-Length header.",
                    HTTPStatus.BAD_REQUEST,
                ) from exc
            if length <= 0:
                return {}
            if length > _MAX_BODY_BYTES:
                raise UserFacingError(
                    "payload_too_large",
                    "Request body exceeds 1 MiB limit.",
                    HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                )
            raw = self.rfile.read(length).decode("utf-8", errors="strict")
            self._body_consumed = True
            try:
                obj = json.loads(raw) if raw else {}
            except json.JSONDecodeError as exc:
                raise UserFacingError(
                    "invalid_json",
                    "Malformed JSON body.",
                    HTTPStatus.BAD_REQUEST,
                ) from exc
            if not isinstance(obj, dict):
                raise UserFacingError(
                    "invalid_json_type",
                    "JSON body must be an object.",
                    HTTPStatus.BAD_REQUEST,
                )
            return obj

        def _handle_exception(self, exc: Exception) -> None:
            if isinstance(exc, UserFacingError):
                self._send_error_json(exc.status, exc.code, exc.message)
                return
            if isinstance(exc, sqlite3.OperationalError) and "locked" in str(exc).lower():
                self._send_error_json(
                    HTTPStatus.SERVICE_UNAVAILABLE,
                    "db_locked",
                    "Database is temporarily busy; retry shortly.",
                )
                return
            if isinstance(exc, NoteFormatError):
                self._send_error_json(HTTPStatus.BAD_REQUEST, "note_format_error", str(exc))
                return
            err_id = uuid.uuid4().hex[:8]
            sys.stderr.write(f"[promise-ledger] unhandled {type(exc).__name__} ({err_id})\n")
            self._send_error_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                "internal_error",
                f"Internal server error (ref {err_id}).",
            )

        def do_GET(self) -> None:  # noqa: N802
            if not self._check_request_guards(is_post=False):
                return
            parsed = urlparse(self.path)
            path = parsed.path
            try:
                if path in {"/", "/index.html"}:
                    html = (_STATIC_DIR / "index.html").read_text(encoding="utf-8")
                    rendered = html.replace("__PL_TOKEN__", session_token).encode("utf-8")
                    self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", rendered)
                    return

                if path == "/favicon.ico":
                    self.send_response(HTTPStatus.NO_CONTENT)
                    self.send_header("Content-Length", "0")
                    self._send_security_headers()
                    self.end_headers()
                    return

                if path.startswith("/static/"):
                    asset_name = path.removeprefix("/static/")
                    ctype = _STATIC_TYPES.get(asset_name)
                    if ctype is None:
                        self._send_error_json(
                            HTTPStatus.NOT_FOUND,
                            "asset_not_found",
                            "Static asset not found.",
                        )
                        return
                    asset_bytes = (_STATIC_DIR / asset_name).read_bytes()
                    self._send_bytes(HTTPStatus.OK, ctype, asset_bytes)
                    return

                if path == "/api/state":
                    qs = parse_qs(parsed.query)
                    raw_as_of = (qs.get("as_of") or [ctx.default_as_of.isoformat()])[0]
                    try:
                        as_of = date.fromisoformat(raw_as_of)
                    except ValueError as exc:
                        raise UserFacingError(
                            "invalid_date",
                            "as_of must be YYYY-MM-DD.",
                            HTTPStatus.BAD_REQUEST,
                        ) from exc
                    self._send_json(HTTPStatus.OK, get_state_payload(ctx, as_of))
                    return

                if path.startswith("/api/notes/"):
                    note_id = path.removeprefix("/api/notes/")
                    qs = parse_qs(parsed.query)
                    quote = (qs.get("quote") or [None])[0]
                    self._send_json(HTTPStatus.OK, get_note_payload(ctx, note_id, quote))
                    return

                if path.startswith("/api/jobs/"):
                    job_id = path.removeprefix("/api/jobs/")
                    qs = parse_qs(parsed.query)
                    raw_since = (qs.get("since") or ["0"])[0]
                    try:
                        since = max(0, int(raw_since))
                    except ValueError as exc:
                        raise UserFacingError(
                            "invalid_since",
                            "since must be a non-negative integer.",
                            HTTPStatus.BAD_REQUEST,
                        ) from exc
                    self._send_json(HTTPStatus.OK, runner.get_job(job_id, since=since))
                    return

                self._send_error_json(HTTPStatus.NOT_FOUND, "not_found", "Route not found.")
            except Exception as exc:
                self._handle_exception(exc)

        def do_POST(self) -> None:  # noqa: N802
            if not self._check_request_guards(is_post=True):
                return
            path = urlparse(self.path).path
            try:
                body = self._read_json()

                if path == "/api/gate/preview":
                    self._send_json(HTTPStatus.OK, preview_gate(ctx, body))
                    return

                if path == "/api/jobs":
                    res = start_job_request(ctx, runner, broker, body)
                    self._send_json(HTTPStatus.ACCEPTED, res)
                    return

                if path.startswith("/api/approvals/"):
                    approval_id = path.removeprefix("/api/approvals/")
                    decision = str(body.get("decision") or "").strip()
                    args_sha = str(body.get("args_sha256") or "").strip()
                    res = broker.decide(approval_id, decision=decision, args_sha256=args_sha)
                    self._send_json(HTTPStatus.OK, res)
                    return

                if path == "/api/reset":
                    self._send_json(HTTPStatus.OK, reset_ledger_state(ctx, runner))
                    return

                self._send_error_json(HTTPStatus.NOT_FOUND, "not_found", "Route not found.")
            except Exception as exc:
                self._handle_exception(exc)

        def _reject_method(self) -> None:
            self._send_error_json(
                HTTPStatus.METHOD_NOT_ALLOWED,
                "method_not_allowed",
                "Only GET and POST are supported.",
            )

        def do_PUT(self) -> None:  # noqa: N802
            self._reject_method()

        def do_DELETE(self) -> None:  # noqa: N802
            self._reject_method()

        def do_PATCH(self) -> None:  # noqa: N802
            self._reject_method()

    return _LocalThreadingHTTPServer((host, resolved_port), _Handler)


def run_ui_server(
    ctx: WebAppContext,
    *,
    host: str = "127.0.0.1",
    port: int | None = None,
    open_browser: bool = True,
) -> int:
    """Start the local Web UI server and block until KeyboardInterrupt."""
    server = create_server(ctx, host=host, port=port)
    actual_port = int(server.server_address[1])
    url = f"http://{host}:{actual_port}"
    print(f"Promise Ledger Web UI listening at {url} (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Promise Ledger Web UI.")
    finally:
        server.shutdown()
        server.server_close()
    return 0


__all__ = [
    "WebAppContext",
    "create_server",
    "ensure_seeded",
    "get_state_payload",
    "run_ui_server",
]
