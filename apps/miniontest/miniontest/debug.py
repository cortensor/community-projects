"""Debug helper: save every chat-completion request body the SDK sends, and the reply.

Only JSON bodies are written (never headers, so the API key is not saved).
Files go to .debug/<n>-request.json and .debug/<n>-response.json.
"""

import itertools
import json
from pathlib import Path

import httpx

DUMP_DIR = Path(".debug")
_counter = itertools.count(1)


def _save(name: str, raw: bytes) -> None:
    try:
        data = json.loads(raw)
        text = json.dumps(data, indent=2, ensure_ascii=False)
    except (ValueError, UnicodeDecodeError):
        text = raw.decode("utf-8", errors="replace")
    (DUMP_DIR / name).write_text(text, encoding="utf-8")


def install_http_dump() -> None:
    DUMP_DIR.mkdir(exist_ok=True)
    for old in DUMP_DIR.glob("*.json"):
        old.unlink()
    original_send = httpx.Client.send

    def send(
        self: httpx.Client, request: httpx.Request, *args, **kwargs
    ) -> httpx.Response:
        response = original_send(self, request, *args, **kwargs)
        if "chat/completions" in str(request.url) or request.url.path.endswith(
            "/messages"
        ):
            n = next(_counter)
            _save(f"{n:03d}-request.json", request.content)
            response.read()
            _save(f"{n:03d}-response.json", response.content)
        return response

    httpx.Client.send = send  # type: ignore[method-assign]
    original_async_send = httpx.AsyncClient.send

    async def async_send(
        self: httpx.AsyncClient, request: httpx.Request, *args, **kwargs
    ) -> httpx.Response:
        response = await original_async_send(self, request, *args, **kwargs)
        if "chat/completions" in str(request.url) or request.url.path.endswith(
            "/messages"
        ):
            n = next(_counter)
            _save(f"{n:03d}-request.json", request.content)
            await response.aread()
            _save(f"{n:03d}-response.json", response.content)
        return response

    httpx.AsyncClient.send = async_send  # type: ignore[method-assign]
