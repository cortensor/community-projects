"""Desktop launcher: background Uvicorn server plus optional pywebview window."""

from __future__ import annotations

import logging
import socket
import threading
import time
import webbrowser
from pathlib import Path

import httpx
import uvicorn

from minion_xray.server.app import create_app

logger = logging.getLogger(__name__)


def _try_bind(host: str, port: int) -> socket.socket | None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind((host, port))
    except OSError:
        sock.close()
        return None
    return sock


def find_free_port(preferred: int = 8787, host: str = "127.0.0.1") -> int:
    """Return ``preferred`` when bindable, otherwise ask the OS for a free port."""
    if 1 <= preferred <= 65535:
        probe = _try_bind(host, preferred)
        if probe is not None:
            with probe:
                return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as fallback:
        fallback.bind((host, 0))
        return int(fallback.getsockname()[1])


def wait_for_health(port: int, *, host: str = "127.0.0.1", timeout_s: float = 10.0) -> bool:
    """Poll ``GET /api/health`` until it returns HTTP 200 or the timeout expires."""
    url = f"http://{host}:{port}/api/health"
    deadline = time.monotonic() + max(timeout_s, 0.0)
    while True:
        try:
            response = httpx.get(url, timeout=1.0)
            if response.status_code == 200:
                return True
        except httpx.HTTPError as exc:
            logger.debug("Health probe failed for %s: %s", url, exc)
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)


def _run_webview(url: str) -> bool:
    """Open a native pywebview window; return False when unavailable or failing."""
    try:
        import webview  # type: ignore[import-untyped]
    except Exception as exc:  # noqa: BLE001 - pywebview may fail on missing GUI backends
        logger.debug("pywebview import failed: %s", exc)
        return False
    try:
        webview.create_window(
            "Minion X-Ray",
            url,
            width=1400,
            height=860,
            min_size=(1080, 680),
        )
        webview.start()
    except Exception as exc:  # noqa: BLE001 - missing WebView2/GTK or display errors
        logger.debug("pywebview failed to start: %s", exc)
        print(f"Unable to open native desktop window ({exc}); falling back to browser.")
        return False
    return True


def _run_browser_mode(
    server: uvicorn.Server,
    thread: threading.Thread,
    url: str,
    open_browser: bool,
) -> int:
    print(f"Minion X-Ray is running at {url}")
    if open_browser:
        webbrowser.open(url)
    try:
        while thread.is_alive():
            thread.join(timeout=0.25)
    except KeyboardInterrupt:
        logger.debug("Received KeyboardInterrupt; stopping server")
    finally:
        server.should_exit = True
        thread.join(timeout=10.0)
    return 0


def launch_app(
    *,
    port: int = 8787,
    web_only: bool = False,
    preload_demo: bool = False,
    data_dir: Path | None = None,
    workspace_dir: Path | None = None,
    open_browser: bool = True,
) -> int:
    """Start the local server and open the desktop window (or browser fallback)."""
    actual_port = find_free_port(port)
    app = create_app(
        data_dir=data_dir,
        workspace_dir=workspace_dir,
        proxy_port=actual_port,
        preload_demo=preload_demo,
    )
    config = uvicorn.Config(app, host="127.0.0.1", port=actual_port, log_level="warning")
    server = uvicorn.Server(config)
    server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
    thread = threading.Thread(target=server.run, name="minion-xray-uvicorn", daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{actual_port}"
    try:
        if not wait_for_health(actual_port):
            print(f"Minion X-Ray failed to become ready at {url}")
            return 1
        if web_only:
            return _run_browser_mode(server, thread, url, open_browser)
        if _run_webview(url):
            return 0
        print("pywebview is unavailable or failed to launch; using the default browser.")
        return _run_browser_mode(server, thread, url, open_browser)
    finally:
        server.should_exit = True
        thread.join(timeout=10.0)


__all__ = ["find_free_port", "launch_app", "wait_for_health"]
