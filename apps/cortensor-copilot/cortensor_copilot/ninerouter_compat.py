"""Lightweight local OpenAI-compatible framing & failover adapter for gateways (e.g., 9Router)."""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


class OpenAIGatewayCompatProxy:
    """
    Forwards OpenAI `/v1/*` requests with explicit `stream=False`, extracts the first
    valid JSON object (stripping trailing gateway bytes), and retries transient 502/503/429
    errors across optional fallback models.
    """

    def __init__(
        self,
        upstream_base_url: str,
        api_key: str,
        *,
        fallback_models: list[str] | None = None,
        request_timeout: float = 120.0,
    ) -> None:
        self.upstream_base = upstream_base_url.rstrip("/")
        if self.upstream_base.endswith("/v1"):
            self.upstream_base = self.upstream_base[:-3]
        self._api_key = api_key
        self._fallback_models = list(fallback_models or [])
        self._request_timeout = request_timeout
        self.hop_metrics: list[dict[str, Any]] = []
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        assert self._server is not None
        host, port = self._server.server_address
        return f"http://{host}:{port}/v1"

    def __enter__(self) -> "OpenAIGatewayCompatProxy":
        proxy_ref = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                pass

            def do_POST(self) -> None:
                n = int(self.headers.get("Content-Length", "0"))
                req_j = json.loads(self.rfile.read(n).decode("utf-8"))
                req_j["stream"] = False
                req_j.setdefault("reasoning_effort", "low")
                # Work around OpenMinion 0.1.25 evaluator.py:261 hardcoded max_tokens=1200
                # which truncates ClosureJudgment submit_output on reasoning models + rich Pydantic JSON.
                if "max_tokens" in req_j and isinstance(req_j["max_tokens"], int) and req_j["max_tokens"] < 4096:
                    req_j["max_tokens"] = 4096

                primary = req_j.get("model")
                models_to_try = [m for m in [primary, *proxy_ref._fallback_models] if m]
                seen: set[str] = set()
                ordered_models = [m for m in models_to_try if not (m in seen or seen.add(m))]

                raw_resp = b'{"error":{"message":"no models attempted"}}'
                code = 502
                used_model = primary
                t0 = time.perf_counter()

                for mid in ordered_models:
                    req_j["model"] = mid
                    used_model = mid
                    fwd = urllib.request.Request(
                        f"{proxy_ref.upstream_base}{self.path}",
                        data=json.dumps(req_j).encode("utf-8"),
                        headers={
                            "Content-Type": "application/json",
                            "Authorization": f"Bearer {proxy_ref._api_key}",
                        },
                    )
                    try:
                        with urllib.request.urlopen(fwd, timeout=proxy_ref._request_timeout) as resp:
                            raw_resp = resp.read()
                            code = resp.status
                            if code == 200:
                                break
                    except urllib.error.HTTPError as exc:
                        code = exc.code
                        raw_resp = exc.read() or json.dumps({"error": {"message": str(exc)}}).encode("utf-8")
                        if code in (429, 500, 502, 503, 504):
                            time.sleep(1.0)
                            continue
                        break
                    except Exception as exc:
                        code = 502
                        raw_resp = json.dumps({"error": {"message": str(exc)}}).encode("utf-8")
                        time.sleep(1.0)
                        continue

                dec = json.JSONDecoder()
                try:
                    decoded, _ = dec.raw_decode(raw_resp.decode("utf-8", errors="replace").lstrip())
                    clean_resp = json.dumps(decoded).encode("utf-8")
                except Exception:
                    decoded, clean_resp = {}, raw_resp

                dt = round(time.perf_counter() - t0, 2)
                msg = ((decoded.get("choices") or [{}])[0].get("message") or {})
                tool_names = [
                    c.get("function", {}).get("name")
                    for c in (msg.get("tool_calls") or [])
                ]
                proxy_ref.hop_metrics.append({
                    "hop": len(proxy_ref.hop_metrics) + 1,
                    "elapsed_s": dt,
                    "http_status": code,
                    "model": decoded.get("model") or used_model,
                    "tool_calls": tool_names,
                })
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(clean_resp)))
                self.end_headers()
                self.wfile.write(clean_resp)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *args: Any) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
