"""Run external CLI agents through a temporary local Minion X-Ray proxy."""

from __future__ import annotations

import os
import socket
import subprocess
import threading
import time
from collections.abc import Mapping, Sequence
from pathlib import Path

import uvicorn
from fastapi import FastAPI

from minion_xray.models import PROVIDER_PRESETS, ProviderPresetId, TraceRunDetail
from minion_xray.proxy.routes import ProxyRouteRegistry, create_proxy_router
from minion_xray.storage.db import TraceStore

_BASE_URL_ENV_NAMES = (
    "OPENAI_BASE_URL",
    "OPENAI_API_BASE",
    "ANTHROPIC_BASE_URL",
    "DEEPSEEK_BASE_URL",
    "OPENCODE_BASE_URL",
    "GROQ_BASE_URL",
)
_SERVER_START_TIMEOUT_SEC = 5.0


def build_wrap_env(
    base_env: Mapping[str, str],
    *,
    proxy_port: int,
    preset: ProviderPresetId,
    run_id: str,
) -> dict[str, str]:
    """Return a child-process environment pointing provider SDKs at the proxy."""

    env = dict(base_env)
    base_url = f"http://127.0.0.1:{proxy_port}/proxy/{preset}/{run_id}"
    for name in _BASE_URL_ENV_NAMES:
        env[name] = base_url
    return env


def format_wrap_summary(detail: TraceRunDetail) -> str:
    """Render a compact human-readable summary of a wrapped CLI run."""

    lines = [
        f"Minion X-Ray wrap summary: {detail.title} ({detail.run_id})",
        (
            f"Calls: {detail.call_count} | Tokens: input {detail.input_tokens}, "
            f"output {detail.output_tokens}, cached {detail.cached_input_tokens}"
        ),
        (
            f"Cache hit rate: {detail.cache_hit_ratio * 100:.1f}% | "
            f"Estimated cost: ${detail.total_estimated_cost_usd:.4f}"
        ),
    ]
    if detail.findings:
        lines.append(f"Findings ({len(detail.findings)}):")
        for finding in detail.findings:
            lines.append(
                f" - [{finding.severity}] {finding.code} (call #{finding.call_index}): "
                f"{finding.title} - {finding.summary}"
            )
    else:
        lines.append("Findings: none")
    return "\n".join(lines)


def _build_app(store: TraceStore, registry: ProxyRouteRegistry) -> FastAPI:
    app = FastAPI()
    app.include_router(create_proxy_router(store, registry))
    return app


def _start_server(
    app: FastAPI,
) -> tuple[int, socket.socket, uvicorn.Server, threading.Thread]:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    sock.listen(128)
    port = int(sock.getsockname()[1])
    config = uvicorn.Config(app, log_level="warning", access_log=False, lifespan="off")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + _SERVER_START_TIMEOUT_SEC
    while not server.started and thread.is_alive() and time.monotonic() < deadline:
        time.sleep(0.02)
    if not server.started:
        server.should_exit = True
        sock.close()
        raise RuntimeError("Temporary proxy server failed to start")
    return port, sock, server, thread


def _stop_server(server: uvicorn.Server, sock: socket.socket, thread: threading.Thread) -> None:
    server.should_exit = True
    thread.join(timeout=5.0)
    if thread.is_alive():
        server.force_exit = True
        thread.join(timeout=2.0)
    sock.close()


def run_wrapped_command(
    command: Sequence[str],
    *,
    preset: ProviderPresetId,
    upstream_base_url: str | None = None,
    db_path: Path | None = None,
    title: str | None = None,
) -> int:
    """Run an external CLI with a temporary local proxy and print its trace summary."""

    database = db_path if db_path is not None else Path.cwd() / "data" / "minion_xray.db"
    database.parent.mkdir(parents=True, exist_ok=True)
    store = TraceStore(database)
    registry = ProxyRouteRegistry()
    upstream = upstream_base_url or PROVIDER_PRESETS[preset].upstream_base_url
    registry.register(preset, upstream)
    run = store.create_run(title=title or f"wrap {preset}", source="live")
    exit_code = 1
    sock: socket.socket | None = None
    server: uvicorn.Server | None = None
    thread: threading.Thread | None = None
    try:
        app = _build_app(store, registry)
        port, sock, server, thread = _start_server(app)
        env = build_wrap_env(os.environ, proxy_port=port, preset=preset, run_id=run.run_id)
        completed = subprocess.run(list(command), env=env, check=False)
        exit_code = int(completed.returncode)
    finally:
        if server is not None and sock is not None and thread is not None:
            _stop_server(server, sock, thread)
        store.update_run_status(run.run_id, "completed" if exit_code == 0 else "failed")
        detail = store.get_run_detail(run.run_id)
        store.close()
    if detail is not None:
        print(format_wrap_summary(detail))
    return exit_code
