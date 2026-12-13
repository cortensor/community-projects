"""Launcher for the Market Brief Agent.

Wires the free OpenRouter model credential in at runtime: it asks authd
for a short-lived surrogate for the registered custom.openrouter
connection and puts it in OPENROUTER_API_KEY for the agent process only.
The real key is never printed, never written to disk, and never leaves
this process except inside the approved request to openrouter.ai, where
Sentinel swaps the surrogate for the real key.

Usage:
    python3 run.py "How is BTC doing today?"
    python3 run.py --session demo-1 "And SOL?"
"""

from __future__ import annotations

import os
import subprocess
import sys

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import dynamic_credential_entry  # noqa: E402

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
VENV_PYTHON = os.path.join(PROJECT_DIR, ".venv", "bin", "python")
CONNECTION = "custom.openrouter"


def _sanitize_no_proxy(env: dict[str, str]) -> None:
    """Drop bracketed IPv6 entries from no_proxy/NO_PROXY.

    httpx parses every no_proxy entry as a URL pattern, and bracketed
    IPv6 literals such as "[::1]" crash it with
    ``InvalidURL: Invalid port: ':1]'``. The VM image ships those
    entries by default. Plain hosts and IPv4 entries are kept.
    """
    for key in ("no_proxy", "NO_PROXY"):
        value = env.get(key)
        if not value:
            continue
        kept = [
            entry
            for entry in (item.strip() for item in value.split(","))
            if entry and not entry.startswith("[")
        ]
        env[key] = ",".join(kept)


def main(argv: list[str]) -> int:
    entry = dynamic_credential_entry(CONNECTION)
    surrogate = str(entry["surrogate"]).strip()
    if not surrogate.startswith("hsurr:"):
        print("run.py: credential surrogate unavailable", file=sys.stderr)
        return 1
    env = dict(os.environ)
    _sanitize_no_proxy(env)
    env["OPENROUTER_API_KEY"] = surrogate
    env["OPENMINION_HOME"] = PROJECT_DIR
    env["OPENMINION_DATA_ROOT"] = os.path.join(PROJECT_DIR, ".openminion")
    env["PYTHONPATH"] = PROJECT_DIR + os.pathsep + env.get("PYTHONPATH", "")
    command = [VENV_PYTHON, "-m", "market_brief.agent", *argv]
    return subprocess.call(command, env=env)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
