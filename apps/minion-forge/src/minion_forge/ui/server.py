"""Zero-dependency HTTP server for the MinionForge v0.3.1 Web Studio."""

from __future__ import annotations

from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import threading
from typing import Any
from urllib.parse import unquote, urlparse

import openminion

from minion_forge import __version__
from minion_forge.config import (
    DEFAULT_AUDIT_REPORT_PATH,
    DEFAULT_RUNS_DIR,
    PROJECT_ROOT,
    load_forge_settings,
)
from minion_forge.exporter import (
    ExportNotFoundError,
    ExportSecurityError,
    ExportUnavailableError,
    build_bundle_zip_bytes,
    prepare_plugin_export,
)
from minion_forge.workflow import PRESET_GOALS, list_saved_traces, run_forge_workflow

UI_DIR = Path(__file__).resolve().parent
INDEX_HTML_PATH = UI_DIR / "index.html"
DEFAULT_PATCH_PATH = PROJECT_ROOT / "patches" / "openminion_pr_940.patch"
DEFAULT_PATCH_GUIDE_PATH = PROJECT_ROOT / "patches" / "OPENMINION_PR_940_GUIDE.md"


class StudioHandler(BaseHTTPRequestHandler):
    """Serves the single-file Web Studio and CSRF-guarded JSON APIs for MinionForge."""

    def __init__(
        self,
        *args: Any,
        runs_dir: Path,
        audit_path: Path,
        patch_path: Path,
        csrf_token: str,
        forge_lock: threading.Lock,
        **kwargs: Any,
    ) -> None:
        self.runs_dir = runs_dir
        self.audit_path = audit_path
        self.patch_path = patch_path
        self.csrf_token = csrf_token
        self.forge_lock = forge_lock
        super().__init__(*args, **kwargs)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send_json(self, status: int, payload: Any) -> None:
        raw = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _send_html(self, status: int, html: str) -> None:
        raw = html.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _send_bytes(
        self,
        status: int,
        data: bytes,
        *,
        content_type: str,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    def _is_allowed_local_origin(self) -> bool:
        host_header = str(self.headers.get("Host") or "").strip().lower()
        host_only = host_header.split(":")[0]
        if host_only not in {"127.0.0.1", "localhost"}:
            return False
        origin = str(self.headers.get("Origin") or "").strip()
        if not origin:
            return True
        parsed = urlparse(origin)
        return (parsed.hostname or "").lower() in {"127.0.0.1", "localhost"}

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path in {"/", "/index.html"}:
            self._send_html(HTTPStatus.OK, INDEX_HTML_PATH.read_text(encoding="utf-8"))
            return

        if parsed.path == "/api/health":
            settings = load_forge_settings(mode="auto", runs_dir=self.runs_dir)
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "version": __version__,
                    "openminion_version": openminion.__version__,
                    "live_ready": settings.mode == "live",
                    "default_model": settings.model,
                    "csrf_token": self.csrf_token,
                    "presets": PRESET_GOALS,
                },
            )
            return

        if parsed.path == "/api/runs":
            self._send_json(
                HTTPStatus.OK,
                {
                    "runs": list_saved_traces(self.runs_dir),
                    "presets": PRESET_GOALS,
                },
            )
            return

        if parsed.path.startswith("/api/runs/") and parsed.path.endswith("/export.zip"):
            if not self._is_allowed_local_origin():
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Forbidden Origin/Host"})
                return
            raw_run_id = unquote(parsed.path[len("/api/runs/") : -len("/export.zip")])
            try:
                prepared = prepare_plugin_export(runs_dir=self.runs_dir, run_id=raw_run_id)
                zip_bytes = build_bundle_zip_bytes(prepared)
            except ExportSecurityError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            except ExportNotFoundError as exc:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
                return
            except ExportUnavailableError as exc:
                self._send_json(HTTPStatus.CONFLICT, {"error": str(exc)})
                return
            self._send_bytes(
                HTTPStatus.OK,
                zip_bytes,
                content_type="application/zip",
                extra_headers={
                    "Content-Disposition": f'attachment; filename="{prepared.plugin_slug}-{prepared.run_id}.zip"',
                    "Cache-Control": "no-store",
                    "X-Content-Type-Options": "nosniff",
                    "X-MinionForge-Export-Source": prepared.source,
                    "X-MinionForge-Plugin-Checksum": prepared.checksum,
                },
            )
            return

        if parsed.path == "/api/audit":
            if self.audit_path.exists():
                try:
                    data = json.loads(self.audit_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    self._send_json(
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        {"error": "Failed to read audit report"},
                    )
                    return
                self._send_json(HTTPStatus.OK, data)
            else:
                self._send_json(HTTPStatus.OK, {"blocks": [], "findings": []})
            return

        if parsed.path == "/api/upstream-patch":
            patch_text = (
                self.patch_path.read_text(encoding="utf-8", errors="replace")
                if self.patch_path.exists()
                else ""
            )
            guide_text = (
                DEFAULT_PATCH_GUIDE_PATH.read_text(encoding="utf-8", errors="replace")
                if DEFAULT_PATCH_GUIDE_PATH.exists()
                else ""
            )
            self._send_json(
                HTTPStatus.OK,
                {
                    "issue": 940,
                    "branch": "fix/windows-console-encoding-940",
                    "title": "fix(cli): bound non-UTF-8 TTY errors and ASCII JSON fallback",
                    "patch_available": bool(patch_text),
                    "patch": patch_text,
                    "guide": guide_text,
                    "contributions": [
                        {
                            "kind": "PR",
                            "number": 984,
                            "refs": "#940",
                            "status": "Open · Awaiting CI & Merge",
                            "url": "https://github.com/OpenMinion/openminion/pull/984",
                            "title": "fix(cli): bound non-UTF-8 TTY errors and ASCII JSON fallback",
                            "summary": "Process-owned interactive cp936/cp1252 TTY boundary + strict preflight single-write ASCII JSON fallback; rebased cleanly at 8109305.",
                        },
                        {
                            "kind": "Original Bug Issue",
                            "number": 1006,
                            "refs": "BUG-INDENT-STRIP-0125",
                            "status": "Open · Confirmed (Proposal Supported, Hold Pending)",
                            "url": "https://github.com/OpenMinion/openminion/issues/1006",
                            "title": "llm(providers): _sanitize_visible_assistant_text strips leading indentation from content lines",
                            "summary": "Discovered while building MinionForge: message_payloads.py:93 unconditionally strips leading spaces/tabs across OpenAI, OpenRouter, and Ollama responses. Confirmed by @wireindevice as content corruption with our bounded one-line proposal supported (awaiting Dec 9 UTC scope-hold checkpoint); MinionForge works around this locally via _preserve_code_indentation_workaround().",
                        },
                    ],
                },
            )
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown route: {parsed.path}"})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path != "/api/forge":
            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown route: {parsed.path}"})
            return

        if not self._is_allowed_local_origin():
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Forbidden Origin/Host"})
            return

        content_type = str(self.headers.get("Content-Type") or "").lower()
        if not content_type.startswith("application/json"):
            self._send_json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "Content-Type must be application/json"})
            return

        token = str(self.headers.get("X-MinionForge-Token") or "").strip()
        if not secrets.compare_digest(token, self.csrf_token):
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Missing or invalid X-MinionForge-Token"})
            return

        raw_len = self.headers.get("Content-Length")
        if raw_len is None or not str(raw_len).strip():
            self._send_json(HTTPStatus.LENGTH_REQUIRED, {"error": "Content-Length header is required"})
            return
        try:
            length = int(str(raw_len).strip())
        except ValueError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid Content-Length header"})
            return
        if length < 0 or length > 65536:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Content-Length out of range"})
            return

        raw_body = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid JSON: {exc}"})
            return

        if not isinstance(body, dict):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "JSON body must be an object"})
            return

        goal = str(body.get("goal") or "").strip()
        if not goal:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "'goal' is required"})
            return
        if len(goal) > 2000:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "'goal' exceeds 2000 character limit"})
            return

        mode = str(body.get("mode") or "echo").strip().lower()
        slug = str(body.get("slug") or "").strip() or None

        if not self.forge_lock.acquire(blocking=False):
            self._send_json(
                HTTPStatus.CONFLICT,
                {"error": "Another forge run is currently in progress. Please wait for it to finish."},
            )
            return

        try:
            artifacts = run_forge_workflow(
                goal=goal,
                mode=mode,
                plugin_slug=slug,
                runs_dir=self.runs_dir,
            )
            self._send_json(HTTPStatus.OK, artifacts.trace)
        except Exception as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})
        finally:
            self.forge_lock.release()


def create_studio_server(
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    runs_dir: Path | None = None,
    audit_path: Path | None = None,
    patch_path: Path | None = None,
) -> ThreadingHTTPServer:
    """Create a configured ThreadingHTTPServer for MinionForge Web Studio."""
    resolved_runs = (runs_dir or DEFAULT_RUNS_DIR).resolve()
    resolved_audit = (audit_path or DEFAULT_AUDIT_REPORT_PATH).resolve()
    resolved_patch = (patch_path or DEFAULT_PATCH_PATH).resolve()
    csrf_token = secrets.token_hex(16)
    forge_lock = threading.Lock()
    handler = partial(
        StudioHandler,
        runs_dir=resolved_runs,
        audit_path=resolved_audit,
        patch_path=resolved_patch,
        csrf_token=csrf_token,
        forge_lock=forge_lock,
    )
    return ThreadingHTTPServer((host, port), handler)


def serve_studio(
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    runs_dir: Path | None = None,
    audit_path: Path | None = None,
    patch_path: Path | None = None,
) -> None:
    """Start the MinionForge Web Studio server until interrupted."""
    server = create_studio_server(
        host=host,
        port=port,
        runs_dir=runs_dir,
        audit_path=audit_path,
        patch_path=patch_path,
    )
    actual_host, actual_port = server.server_address[:2]
    print(f"MinionForge Studio listening at http://{actual_host}:{actual_port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
