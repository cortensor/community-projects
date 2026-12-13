"""PulsePay Webhook & Order Service (built-in chaos-engineering demo target).

Bind strictly to ``127.0.0.1`` on an ephemeral port (never ``0.0.0.0``).
Contains four intentional, realistic production bugs so PreMortemMinion can
discover, exploit, patch, and re-verify them end-to-end.
"""

from __future__ import annotations

import ast
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
import sys
import threading
import time
import traceback
from typing import Any

import httpx

ALLOWED_METHODS = frozenset({"GET", "POST"})
MAX_BODY_BYTES = 1_048_576  # 1 MiB guard against oversized payloads


def _security_headers() -> dict[str, str]:
    return {
        "Content-Type": "application/json",
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Cache-Control": "no-store",
    }


def _json_response(
    status_code: int, payload: dict[str, Any]
) -> tuple[int, dict[str, str], bytes]:
    body = json.dumps(payload, ensure_ascii=True, sort_keys=True).encode("utf-8")
    return status_code, _security_headers(), body


class PulsePayApp:
    """In-memory order, webhook, refund, and idempotent charge service."""

    def __init__(self) -> None:
        self.balance_cents: int = 100_000
        self.processed_keys: dict[str, dict[str, Any]] = {}
        self.charges: list[dict[str, Any]] = []
        self.refunds: list[dict[str, Any]] = []
        self.webhooks: list[dict[str, Any]] = []

    def handle_request(
        self,
        method: str,
        path: str,
        body: bytes = b"",
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        del headers
        upper_method = (method or "").upper()
        if upper_method not in ALLOWED_METHODS:
            return _json_response(
                405,
                {"error": "method_not_allowed", "allowed": sorted(ALLOWED_METHODS)},
            )

        if len(body) > MAX_BODY_BYTES:
            return _json_response(413, {"error": "payload_too_large"})

        clean_path = (path or "/").split("?", 1)[0]

        if upper_method == "GET" and clean_path == "/health":
            return _json_response(
                200,
                {
                    "status": "ok",
                    "service": "pulsepay-billing",
                    "balance_cents": self.balance_cents,
                    "charge_count": len(self.charges),
                },
            )

        if upper_method != "POST":
            return _json_response(404, {"error": "not_found"})

        try:
            payload = json.loads(body.decode("utf-8")) if body else {}
        except (UnicodeDecodeError, json.JSONDecodeError):
            return _json_response(400, {"error": "invalid_json"})

        try:
            if clean_path == "/orders/quote":
                return self._handle_order_quote(payload)
            if clean_path == "/webhooks/payment":
                return self._handle_payment_webhook(payload)
            if clean_path == "/refunds":
                return self._handle_refund(payload)
            if clean_path == "/charges":
                return self._handle_charge(payload)
            return _json_response(404, {"error": "not_found"})
        except Exception as exc:  # noqa: BLE001 — intentionally caught to return HTTP 500 evidence
            tb_lines = traceback.format_exc().strip().splitlines()
            return _json_response(
                500,
                {
                    "error": "internal_server_error",
                    "exception_type": type(exc).__name__,
                    "detail": str(exc),
                    "traceback_tail": tb_lines[-3:] if tb_lines else [],
                },
            )

    def _handle_order_quote(
        self, payload: Any
    ) -> tuple[int, dict[str, str], bytes]:
        # BUG 1: ZeroDivisionError when items is empty or total quantity == 0
        if not isinstance(payload, dict):
            return _json_response(400, {"error": "invalid_payload"})
        items = payload.get("items", [])
        discount_pct = float(payload.get("discount_pct", 0))
        total_cents = sum(
            int(item["unit_cents"]) * int(item["quantity"]) for item in items
        )
        total_qty = sum(int(item["quantity"]) for item in items)
        discounted_total = int(round(total_cents * (1.0 - discount_pct / 100.0)))
        avg_unit_cents = discounted_total / total_qty
        return _json_response(
            200,
            {
                "total_cents": discounted_total,
                "total_qty": total_qty,
                "avg_unit_cents": avg_unit_cents,
            },
        )

    def _handle_payment_webhook(
        self, payload: Any
    ) -> tuple[int, dict[str, str], bytes]:
        # BUG 2: Null/non-dict payload or data field triggers TypeError / AttributeError
        event_type = payload.get("event")
        data = payload["data"]
        amount_cents = int(data["amount_cents"])
        payment_id = str(data.get("payment_id", "unknown"))
        record = {
            "event": event_type,
            "payment_id": payment_id,
            "amount_cents": amount_cents,
        }
        self.webhooks.append(record)
        return _json_response(200, {"accepted": True, "webhook": record})

    def _handle_refund(self, payload: Any) -> tuple[int, dict[str, str], bytes]:
        # BUG 3: Negative or zero refund amount is accepted and increases balance
        if not isinstance(payload, dict):
            return _json_response(400, {"error": "invalid_payload"})
        order_id = str(payload.get("order_id", "")).strip()
        if not order_id:
            return _json_response(400, {"error": "order_id_required"})
        amount_cents = int(payload.get("amount_cents", 0))
        self.balance_cents -= amount_cents
        refund_record = {"order_id": order_id, "amount_cents": amount_cents}
        self.refunds.append(refund_record)
        return _json_response(
            200,
            {
                "refunded": True,
                "refund": refund_record,
                "balance_cents": self.balance_cents,
            },
        )

    def _handle_charge(self, payload: Any) -> tuple[int, dict[str, str], bytes]:
        # BUG 4: Non-atomic idempotency check allows concurrent replay double-charge
        if not isinstance(payload, dict):
            return _json_response(400, {"error": "invalid_payload"})
        idempotency_key = str(payload.get("idempotency_key", "")).strip()
        if not idempotency_key:
            return _json_response(400, {"error": "idempotency_key_required"})
        amount_cents = int(payload.get("amount_cents", 0))
        if amount_cents <= 0:
            return _json_response(400, {"error": "amount_must_be_positive"})

        if idempotency_key in self.processed_keys:
            return _json_response(
                409,
                {
                    "error": "duplicate_idempotency_key",
                    "existing_charge": self.processed_keys[idempotency_key],
                },
            )

        # Simulate realistic ledger/gateway check latency opening TOCTOU window
        time.sleep(0.03)
        charge_record = {
            "charge_id": f"chg_{len(self.charges) + 1}",
            "idempotency_key": idempotency_key,
            "amount_cents": amount_cents,
        }
        self.charges.append(charge_record)
        self.processed_keys[idempotency_key] = charge_record
        self.balance_cents += amount_cents
        return _json_response(
            200,
            {
                "charged": True,
                "charge": charge_record,
                "charge_count": len(self.charges),
                "balance_cents": self.balance_cents,
            },
        )


def create_in_process_transport(app: PulsePayApp) -> httpx.MockTransport:
    """Create an ``httpx.MockTransport`` forwarding directly to ``PulsePayApp``."""

    def _handler(request: httpx.Request) -> httpx.Response:
        status, resp_headers, resp_body = app.handle_request(
            method=request.method,
            path=request.url.raw_path.decode("ascii"),
            body=request.content,
            headers=dict(request.headers),
        )
        return httpx.Response(status_code=status, headers=resp_headers, content=resp_body)

    return httpx.MockTransport(_handler)


class DemoTargetServer:
    """Thread-safe local loopback HTTP server wrapping :class:`PulsePayApp`."""

    def __init__(self, app: PulsePayApp | None = None, *, host: str = "127.0.0.1") -> None:
        if host not in {"127.0.0.1", "localhost"}:
            raise ValueError(f"DemoTargetServer must bind to loopback only, got {host!r}")
        self.app = app or PulsePayApp()
        self.host = host
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def port(self) -> int:
        if self._server is None:
            raise RuntimeError("Server is not started")
        return int(self._server.server_address[1])

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def start(self) -> str:
        app = self.app

        class _Handler(BaseHTTPRequestHandler):
            def _dispatch(self) -> None:
                length = int(self.headers.get("Content-Length", "0") or "0")
                raw_body = self.rfile.read(min(max(length, 0), MAX_BODY_BYTES + 1))
                status, headers, payload = app.handle_request(
                    method=self.command,
                    path=self.path,
                    body=raw_body,
                    headers=dict(self.headers),
                )
                self.send_response(status)
                for key, val in headers.items():
                    self.send_header(key, val)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def do_GET(self) -> None:  # noqa: N802
                self._dispatch()

            def do_POST(self) -> None:  # noqa: N802
                self._dispatch()

            def do_PUT(self) -> None:  # noqa: N802
                self._dispatch()

            def do_DELETE(self) -> None:  # noqa: N802
                self._dispatch()

            def do_TRACE(self) -> None:  # noqa: N802
                self._dispatch()

            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                del format, args

        self._server = ThreadingHTTPServer((self.host, 0), _Handler)
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="pulsepay-demo-server",
            daemon=True,
        )
        self._thread.start()
        return self.base_url

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def __enter__(self) -> "DemoTargetServer":
        self.start()
        return self

    def __exit__(self, *args: object) -> None:
        del args
        self.stop()


def load_app_from_file(path: Path) -> PulsePayApp:
    """Validate syntax with ``ast.parse`` and instantiate ``PulsePayApp`` from ``path``."""
    resolved = path.resolve(strict=True)
    source = resolved.read_text(encoding="utf-8")
    ast.parse(source, filename=str(resolved))
    module_name = f"_premortem_target_{resolved.stem}_{abs(hash(str(resolved)))}"
    spec = importlib.util.spec_from_file_location(module_name, str(resolved))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not create module spec for {resolved}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    app_cls = getattr(module, "PulsePayApp", None)
    if app_cls is None:
        raise RuntimeError(f"{resolved} does not define PulsePayApp")
    return app_cls()


if __name__ == "__main__":
    with DemoTargetServer() as server:
        print(json.dumps({"host": server.host, "port": server.port}), flush=True)
        try:
            while True:
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass

