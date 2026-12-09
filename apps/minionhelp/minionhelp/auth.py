"""Credential handling for MinionHelp.

Two environment facts that shape this module (both verified live 2026-12-04):

1. The VM's egress proxy password rotates, and the proxy URL's ``no_proxy``
   list contains IPv6 bracketed entries (``[::1]``, ``*[::1]``,
   ``[fd8b:...]``). Python's httpx — the HTTP client OpenMinion uses —
   raises ``InvalidURL: Invalid port: ':1]'`` on those entries, while curl
   and Node tolerate them. Fix: strip bracketed / wildcard entries from
   ``no_proxy``/``NO_PROXY`` before any httpx client is created.

2. Model keys live in the runtime vault, never in files. Each run fetches a
   fresh short-lived surrogate (``hsurr:...``) from authd over its unix
   socket; the egress proxy swaps it for the real key on the way out.
   If a real ``*_API_KEY`` env var is already set (the deploy path), it is
   used as-is. Surrogate values are never printed or logged.
"""

from __future__ import annotations

import json
import os
import socket

AUTHD_SOCKET = os.environ.get("JARVIS_AUTHD_SOCK", "/run/hatch/auth/authd.sock")

# Provider -> (vault credential name, env var, default model)
PROVIDERS = {
    "groq": ("custom.groq", "GROQ_API_KEY", "openai/gpt-oss-120b"),
    "openrouter": ("custom.openrouter", "OPENROUTER_API_KEY", "nvidia/nemotron-3-ultra-550b-a55b:free"),
    # SandBase is an OpenAI-compatible endpoint, so the SDK sees it through
    # its "openai" runtime adapter with a custom base URL (preset
    # "custom-openai-compatible"). The credential env is the preset's
    # OPENAI_COMPATIBLE_API_KEY, not a SandBase-specific variable — so a
    # second custom endpoint would need its own env var handling.
    "sandbase": ("custom.sandbase", "OPENAI_COMPATIBLE_API_KEY", "deepseek/deepseek-v4.1-flash:free"),
}

# MinionHelp provider -> (SDK runtime adapter, custom base URL, connection id).
# Only custom OpenAI-compatible endpoints need an entry here; groq and
# openrouter are native SDK presets and use their own provider id.
CUSTOM_ENDPOINTS = {
    "sandbase": ("openai", "https://api.sandbase.ai/v1", "custom-openai-compatible"),
}


def sanitize_proxy_env() -> dict[str, str]:
    """Drop httpx-hostile entries from no_proxy/NO_PROXY.

    httpx parses ``no_proxy`` entries as host patterns; bracketed IPv6
    literals (``[::1]``) and wildcarded ones (``*[::1]``) make it raise
    ``InvalidURL`` for every request. Bare IPv6 addresses (``::1``) and
    IPv4/hostnames are kept. Returns the values that were set.
    """
    applied: dict[str, str] = {}
    for key in ("no_proxy", "NO_PROXY"):
        val = os.environ.get(key, "")
        if not val:
            continue
        parts = [p.strip() for p in val.split(",") if p.strip()]
        keep = [p for p in parts if "[" not in p and "*" not in p]
        cleaned = ",".join(keep)
        os.environ[key] = cleaned
        applied[key] = cleaned
    return applied


def get_surrogate(vault_name: str, timeout: float = 10.0) -> str:
    """Fetch a fresh short-lived surrogate for a vault credential.

    POSTs ``{"name": <vault_name>}`` to authd's ``/v1/credentials/surrogate``
    over its unix socket and returns the ``access_token`` surrogate, which
    always starts with ``hsurr:``. Raises RuntimeError on any failure.
    The surrogate value itself is never logged by this function.
    """
    body = json.dumps({"name": vault_name})
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect(AUTHD_SOCKET)
        sock.sendall(
            (
                "POST /v1/credentials/surrogate HTTP/1.1\r\n"
                "Host: localhost\r\n"
                "Content-Type: application/json\r\n"
                f"Content-Length: {len(body)}\r\n"
                "Connection: close\r\n\r\n" + body
            ).encode()
        )
        resp = b""
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            resp += chunk
    finally:
        sock.close()
    _, _, payload = resp.partition(b"\r\n\r\n")
    try:
        data = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise RuntimeError("authd surrogate response was not JSON") from exc
    for entry in data.get("credentials", []):
        if entry.get("name") == "access_token":
            surrogate = str(entry.get("surrogate") or "").strip()
            if surrogate.startswith("hsurr:"):
                return surrogate
    raise RuntimeError(f"authd returned no usable surrogate for {vault_name}")


def ensure_provider_key(provider: str) -> str:
    """Make sure the provider's API key env var is set; return which source.

    Returns "env" when a key was already present, "surrogate" when a fresh
    vault surrogate was fetched. Raises RuntimeError when neither works.
    The key value is never returned or printed.
    """
    if provider not in PROVIDERS:
        raise ValueError(f"unknown provider {provider!r}; choose from {sorted(PROVIDERS)}")
    vault_name, env_var, _model = PROVIDERS[provider]
    if os.environ.get(env_var):
        return "env"
    os.environ[env_var] = get_surrogate(vault_name)
    return "surrogate"


def default_model(provider: str) -> str:
    return PROVIDERS[provider][2]
