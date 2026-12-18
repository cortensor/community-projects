"""A local OpenAI-compatible chat endpoint with scripted replies and a request log.

Probes use it to drive openminion end to end without a real model:

    from scripted_provider import ScriptedProvider, configure_openminion
    with ScriptedProvider(reply="pong") as sp:
        cfg = configure_openminion(sp.base_url)
        ...  # Agent(config_path=cfg) ...
        sp.requests  # every chat/completions body the runtime sent
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

Reply = str | dict | Callable[[dict], "str | dict"]


class ScriptedProvider:
    def __init__(self, reply: Reply = "OK", model: str = "scripted-model") -> None:
        self.reply = reply
        self.model = model
        self.requests: list[dict] = []
        self._server: ThreadingHTTPServer | None = None

    @property
    def base_url(self) -> str:
        assert self._server is not None
        return f"http://127.0.0.1:{self._server.server_address[1]}/v1"

    def user_texts(self) -> list[str]:
        """All user-role message texts seen across every request, in order."""
        out = []
        for body in self.requests:
            for m in body.get("messages", []):
                if m.get("role") == "user":
                    c = m.get("content")
                    out.append(c if isinstance(c, str) else json.dumps(c))
        return out

    def _completion(self, body: dict) -> dict:
        r = self.reply(body) if callable(self.reply) else self.reply
        msg = {"role": "assistant", "content": r} if isinstance(r, str) else {"role": "assistant", **r}
        return {
            "id": f"chatcmpl-{len(self.requests)}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": self.model,
            "choices": [{"index": 0, "message": msg, "finish_reason": "tool_calls" if msg.get("tool_calls") else "stop"}],
            "usage": {"prompt_tokens": 11, "completion_tokens": 5, "total_tokens": 16},
        }

    def __enter__(self) -> "ScriptedProvider":
        provider = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a: Any) -> None:  # silence
                pass

            def _send(self, code: int, payload: dict) -> None:
                data = json.dumps(payload).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("X-Request-ID", f"scripted-{len(provider.requests)}")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                self._send(200, {"object": "list", "data": [{"id": provider.model, "object": "model"}]})

            def do_POST(self) -> None:
                n = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(n) or b"{}")
                provider.requests.append(body)
                if body.get("stream"):
                    comp = provider._completion(body)
                    msg = comp["choices"][0]["message"]
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    chunk = {"id": comp["id"], "object": "chat.completion.chunk", "model": provider.model,
                             "choices": [{"index": 0, "delta": msg, "finish_reason": None}]}
                    self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
                    done = {**chunk, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": comp["usage"]}
                    self.wfile.write(f"data: {json.dumps(done)}\n\ndata: [DONE]\n\n".encode())
                    return
                self._send(200, provider._completion(body))

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc: Any) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()


def configure_openminion(base_url: str, model: str = "scripted-model") -> str:
    """Write an openminion config that points at `base_url`; return its path.

    Uses the per-release template Tallyman generated with that release's own `setup` command
    (TALLYMAN_CONFIG_TEMPLATE); falls back to running `openminion setup` when no template exists.
    """
    os.environ["OPENAI_COMPATIBLE_API_KEY"] = "placeholder-not-a-secret"
    root = Path(os.environ.get("OPENMINION_DATA_ROOT") or Path(os.environ.get("OPENMINION_HOME", ".")) / ".openminion")
    root.mkdir(parents=True, exist_ok=True)
    cfg = root / "agents.json"
    template = os.environ.get("TALLYMAN_CONFIG_TEMPLATE")
    if template and Path(template).exists():
        data = json.loads(Path(template).read_text(encoding="utf-8"))

        def patch(node: Any) -> Any:
            if isinstance(node, dict):
                return {k: (base_url if k == "base_url" and isinstance(v, str) else patch(v)) for k, v in node.items()}
            if isinstance(node, list):
                return [model if x == "scripted-model" else patch(x) for x in node]
            return node

        cfg.write_text(json.dumps(patch(data), indent=2), encoding="utf-8")
        return str(cfg)
    env = dict(os.environ)
    cmd = [sys.executable, "-m", "openminion", "setup", "--no-chat", "--provider", "custom-openai-compatible",
           "--base-url", base_url, "--model", model]
    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if r.returncode != 0:
        raise RuntimeError(f"openminion setup failed: {r.stderr or r.stdout}")
    if not cfg.exists():
        found = list(Path(os.environ.get("OPENMINION_HOME", ".")).rglob("agents.json"))
        if not found:
            raise RuntimeError(f"config not found after setup; stdout={r.stdout}")
        cfg = found[0]
    return str(cfg)
