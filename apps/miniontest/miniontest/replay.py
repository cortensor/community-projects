"""Record a real run once, then replay it offline: no API key, no network, no cost.

Recording keeps only the model's responses (local paths and account ids scrubbed) plus a fingerprint of each
request: the tools it offered and its message count. Requests themselves are not saved; they contain local paths.

Replay serves the responses in order. Each request must match the recorded fingerprint, so a replay against
changed code stops with a clear error instead of producing a wrong report. Any other HTTP request is blocked.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import tempfile
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
from typing import Any

import httpx

FORMAT = 1
REPLAY_KEY_ENV = "MINIONTEST_REPLAY_KEY"
_ENV_KEYS = (
    "OPENMINION_HOME",
    "OPENMINION_CONFIG_PATH",
    "OPENMINION_CONFIG_ROOT",
    REPLAY_KEY_ENV,
)


class ReplayError(RuntimeError):
    """The replay cannot continue: out of sync, exhausted, or a non-model request."""


@dataclass
class ReplayState:
    total: int
    served: int = 0
    error: str | None = None
    home: Path | None = None


def _is_model_call(request: httpx.Request) -> bool:
    return "chat/completions" in str(request.url) or request.url.path.endswith(
        "/messages"
    )


def fingerprint(raw: bytes) -> dict[str, Any]:
    """What identifies a pipeline step, independent of the machine: offered tools and message count."""
    try:
        body = json.loads(raw)
    except ValueError:
        return {"tools": [], "messages": 0}
    tools = sorted(
        str(t.get("function", {}).get("name", ""))
        for t in body.get("tools", []) or []
        if isinstance(t, dict)
    )
    return {"tools": tools, "messages": len(body.get("messages", []) or [])}


def scrub(text: str, roots: list[str]) -> str:
    """Replace local paths (any slash style, JSON-escaped or not) and provider account ids."""
    for root in sorted({r for r in roots if r}, key=len, reverse=True):
        forward = root.replace("\\", "/")
        for variant in {root, forward, root.replace("\\", "\\\\")}:
            text = text.replace(variant, "<project>")
    return re.sub(r"org_[A-Za-z0-9]+", "org_[REDACTED]", text)


Intercept = Callable[[httpx.Request], "httpx.Response | None"]
Observe = Callable[[httpx.Request, httpx.Response], None]


def _patch(
    intercept: Intercept | None = None, observe: Observe | None = None
) -> Callable[[], None]:
    """Hook every httpx send. intercept may answer without the network; observe sees real responses.

    Returns a function that restores the original send methods.
    """
    sync_send, async_send = httpx.Client.send, httpx.AsyncClient.send

    def send(
        self: httpx.Client, request: httpx.Request, *args: Any, **kwargs: Any
    ) -> httpx.Response:
        if intercept is not None and (answer := intercept(request)) is not None:
            return answer
        response = sync_send(self, request, *args, **kwargs)
        if observe is not None and _is_model_call(request):
            response.read()
            observe(request, response)
        return response

    async def asend(
        self: httpx.AsyncClient, request: httpx.Request, *args: Any, **kwargs: Any
    ) -> httpx.Response:
        if intercept is not None and (answer := intercept(request)) is not None:
            return answer
        response = await async_send(self, request, *args, **kwargs)
        if observe is not None and _is_model_call(request):
            await response.aread()
            observe(request, response)
        return response

    httpx.Client.send = send  # type: ignore[method-assign]
    httpx.AsyncClient.send = asend  # type: ignore[method-assign]

    def restore() -> None:
        httpx.Client.send = sync_send  # type: ignore[method-assign]
        httpx.AsyncClient.send = async_send  # type: ignore[method-assign]

    return restore


@contextlib.contextmanager
def recording(
    directory: Path, *, module: str, model: str
) -> Iterator[list[dict[str, Any]]]:
    """Save every model response (scrubbed) and request fingerprint under directory."""
    directory.mkdir(parents=True, exist_ok=True)
    for old in directory.glob("*.json"):
        old.unlink()
    roots = [str(Path.cwd().resolve()), str(Path.home())]
    calls: list[dict[str, Any]] = []

    def observe(request: httpx.Request, response: httpx.Response) -> None:
        n = len(calls) + 1
        body = scrub(response.content.decode("utf-8", errors="replace"), roots)
        (directory / f"{n:03d}.json").write_text(
            json.dumps(
                {"status": response.status_code, "body": json.loads(body)}, indent=1
            ),
            encoding="utf-8",
        )
        calls.append(fingerprint(request.content))

    restore = _patch(observe=observe)
    try:
        yield calls
    finally:
        restore()
        manifest = {
            "format": FORMAT,
            "module": module,
            "model": model,
            "openminion": version("openminion"),
            "recorded_at": time.strftime("%Y-%m-%d"),
            "calls": calls,
        }
        (directory / "manifest.json").write_text(
            json.dumps(manifest, indent=1), encoding="utf-8"
        )


def _write_replay_config(home: Path, model: str) -> None:
    from openminion.base.config import AgentProfileConfig, OpenMinionConfig, save_config

    cfg = OpenMinionConfig()
    cfg.agents = {
        "openminion": AgentProfileConfig(
            name="openminion", provider="openai", default_channel="console"
        )
    }
    cfg.default_agent = "openminion"
    cfg.providers.openai.model = model
    cfg.providers.openai.api_key_env = REPLAY_KEY_ENV
    cfg.providers.openai.base_url = "https://replay.invalid/v1"
    cfg.storage.path = str(home / "state.db")
    (home / ".openminion").mkdir(parents=True, exist_ok=True)
    save_config(cfg, str(home / ".openminion" / "agents.json"))


def configured_model(path: Path = Path(".openminion/agents.json")) -> str:
    """Model of the default agent in the local OpenMinion config, for the recording manifest."""
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
        provider = cfg["agents"][cfg["default_agent"]].get("provider", "")
        return str(cfg["providers"].get(provider, {}).get("model") or "unknown")
    except (OSError, ValueError, KeyError, TypeError):
        return "unknown"


def load_manifest(directory: Path) -> dict[str, Any]:
    path = directory / "manifest.json"
    if not path.is_file():
        raise ReplayError(f"no recording at {directory} (manifest.json missing)")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("format") != FORMAT:
        raise ReplayError(f"unsupported recording format {manifest.get('format')!r}")
    return manifest


@contextlib.contextmanager
def replaying(directory: Path) -> Iterator[ReplayState]:
    """Serve recorded responses in order, offline, with an isolated OpenMinion config."""
    manifest = load_manifest(directory)
    expected: list[dict[str, Any]] = manifest["calls"]
    state = ReplayState(total=len(expected))

    def fail(message: str) -> ReplayError:
        state.error = message
        return ReplayError(message)

    def intercept(request: httpx.Request) -> httpx.Response:
        if not _is_model_call(request):
            raise fail(f"replay blocked a non-model request to {request.url.host}")
        n = state.served + 1
        if n > len(expected):
            raise fail(f"recording exhausted after {len(expected)} calls")
        got = fingerprint(request.content)
        if got != expected[n - 1]:
            raise fail(
                f"replay out of sync at call {n}: recorded {expected[n - 1]}, got {got}. "
                "The code changed since this recording; record it again."
            )
        saved = json.loads((directory / f"{n:03d}.json").read_text(encoding="utf-8"))
        state.served = n
        return httpx.Response(saved["status"], json=saved["body"], request=request)

    saved_env = {k: os.environ.get(k) for k in _ENV_KEYS}
    with tempfile.TemporaryDirectory(
        prefix="miniontest-replay-", ignore_cleanup_errors=True
    ) as tmp:
        home = Path(tmp)
        _write_replay_config(home, str(manifest.get("model") or "gpt-4.1-mini"))
        for key in ("OPENMINION_CONFIG_PATH", "OPENMINION_CONFIG_ROOT"):
            os.environ.pop(key, None)
        os.environ["OPENMINION_HOME"] = str(home)
        os.environ[REPLAY_KEY_ENV] = "replay-not-a-key"
        state.home = home
        restore = _patch(intercept=intercept)
        try:
            yield state
        finally:
            restore()
            for key, value in saved_env.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
