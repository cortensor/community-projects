"""Smoke test: verify the Gemini provider works through the OpenMinion SDK.

Gets the GEMINI_API_KEY surrogate from the Secure Vault (never the real key)
and runs one trivial agent turn.
"""

import os
import sys

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import dynamic_credential_entry

WORKSPACE = os.path.expanduser("~/workspace/cortensor-hackathon-5")


def _sanitize_no_proxy() -> None:
    """httpx 0.29 chokes on bracketed IPv6 entries in NO_PROXY (InvalidURL
    "Invalid port: ':1]'"). Strip bracketed entries in-process only."""
    for key in ("NO_PROXY", "no_proxy"):
        value = os.environ.get(key, "")
        if not value:
            continue
        kept = [p.strip() for p in value.split(",") if p.strip() and "[" not in p]
        os.environ[key] = ",".join(kept)


def main() -> int:
    _sanitize_no_proxy()
    entry = dynamic_credential_entry("custom.google-ai-studio")
    os.environ["GEMINI_API_KEY"] = str(entry["surrogate"]).strip()
    os.environ["OPENMINION_DATA_ROOT"] = "/tmp/briefforge-smoke/.openminion"

    from openminion import Agent

    agent = Agent(
        instructions="You are a test assistant. Reply with exactly the single word OK and nothing else.",
        model="gemini-flash-lite-latest",
        config_path=os.path.join(WORKSPACE, "agents.json"),
        name="smoke",
    )
    try:
        result = agent.run("Reply with the single word OK.", timeout_seconds=180)
        print("TEXT:", result.text)
        print("STATS:", result.stats)
        return 0
    finally:
        agent.close()


if __name__ == "__main__":
    sys.exit(main())
