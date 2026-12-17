#!/usr/bin/env python3
"""Launch BriefForge.

Prepares the environment, then runs the CLI:

1. Sanitizes NO_PROXY in-process (httpx 0.29 fails on bracketed IPv6
   entries such as ``[::1]`` with ``InvalidURL: Invalid port``).
2. Fetches the Gemini API key surrogate from the Secure Vault (never the
   real key) and exposes it as GEMINI_API_KEY. Outside this environment
   (no vault available), falls back to the GEMINI_API_KEY env var, which
   the README documents as the standard setup.
3. If the credential is a vault surrogate (``hsurr:``), the vault only
   swaps it for the real key when sent as ``x-goog-api-key`` to the Gemini
   native API, so the local OpenAI->Gemini bridge is started and the
   agent is pointed at it. With a real key, the agent talks to Gemini's
   OpenAI-compatible endpoint directly (see agents.json).
4. Scopes OpenMinion state to the project's own ``.openminion`` dir.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading

WORKSPACE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, WORKSPACE)
try:
    sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
    from dynamic_credentials import dynamic_credential_entry  # noqa: E402
except ImportError:  # outside the Muse environment: use the env var below
    dynamic_credential_entry = None  # type: ignore[assignment]


def _sanitize_no_proxy() -> None:
    for key in ("NO_PROXY", "no_proxy"):
        value = os.environ.get(key, "")
        if not value:
            continue
        kept = [p.strip() for p in value.split(",") if p.strip() and "[" not in p]
        os.environ[key] = ",".join(kept)


def _bridge_config_path(port: int) -> str:
    config = {
        "agents": {"briefforge": {"default_channel": "console", "provider": "openai"}},
        "default_agent": "briefforge",
        "providers": {
            "openai": {
                "base_url": f"http://127.0.0.1:{port}/v1",
                "api_key_env": "BRIEFFORGE_BRIDGE_KEY",
                "model": "gemini-flash-lite-latest",
            }
        },
    }
    handle, path = tempfile.mkstemp(prefix="briefforge-agents-", suffix=".json")
    with os.fdopen(handle, "w", encoding="utf-8") as fh:
        json.dump(config, fh)
    return path


def main() -> int:
    _sanitize_no_proxy()
    if dynamic_credential_entry is not None:
        entry = dynamic_credential_entry("custom.google-ai-studio")
        key = str(entry["surrogate"]).strip()
    else:
        key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not key:
            print(
                "[briefforge] GEMINI_API_KEY is not set "
                "(and no Secure Vault is available here)",
                file=sys.stderr,
            )
            return 2
    os.environ["GEMINI_API_KEY"] = key
    os.environ["OPENMINION_DATA_ROOT"] = os.path.join(WORKSPACE, ".openminion")

    config_path = os.path.join(WORKSPACE, "agents.json")
    server = None
    if key.startswith("hsurr:"):
        # Surrogate keys are only swapped for x-goog-api-key on the native
        # API: route model calls through the local bridge.
        from briefforge.bridge import serve

        os.environ["BRIEFFORGE_GEMINI_KEY"] = key
        os.environ["BRIEFFORGE_BRIDGE_KEY"] = "bridge-local-dummy"
        server = serve("127.0.0.1", 0)
        port = server.server_address[1]
        config_path = _bridge_config_path(port)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        print(f"[briefforge] bridge on 127.0.0.1:{port}", file=sys.stderr)
    else:
        print("[briefforge] direct Gemini endpoint", file=sys.stderr)

    from briefforge.cli import main as cli_main

    argv = ["--config", config_path] + sys.argv[1:]
    try:
        return cli_main(argv)
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    sys.exit(main())
