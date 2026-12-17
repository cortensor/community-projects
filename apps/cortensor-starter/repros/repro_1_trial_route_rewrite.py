"""Repro 1: OpenMinion's Cortensor provider cannot reach the router's keyless trial route.

The public router lists trial (and x402) completions under /api/v1/ only. OpenMinion's
Cortensor provider rewrites any /api/v1/ base URL to /api/v2/, and the rewritten trial
URL does not exist.

Run: uv run python repros/repro_1_trial_route_rewrite.py
Sends one GET to /about and one POST with an empty body (no inference) to the
rewritten URL. Exit code 0 means the problem reproduced.
"""

from __future__ import annotations

import sys

import httpx
from openminion.modules.llm.providers.cortensor.adapter import CortensorProvider

ROUTER = "https://router1-m1.cortensor.app"
TRIAL_V1 = f"{ROUTER}/api/v1/trial/completions"


def main() -> int:
    provider = CortensorProvider()
    resolved = provider._resolve_completion_url(TRIAL_V1)
    print(f"configured base_url : {TRIAL_V1}")
    print(f"OpenMinion calls    : {resolved}")

    with httpx.Client(timeout=20.0) as client:
        about = client.get(f"{ROUTER}/api/v1/about").json()
        raw = about.get("endpoints", about.get("available_endpoints", []))
        paths = [str(item.get("path", "")) if isinstance(item, dict) else str(item) for item in raw]
        trial = sorted(p for p in paths if "/trial/" in p)
        print("router trial routes :", ", ".join(trial) or "see /api/v1/about")
        print("v2 trial completions listed:", any(p.startswith("/api/v2/trial/completions") for p in trial))
        probe = client.post(resolved, json={})
        print(f"POST {resolved} -> HTTP {probe.status_code}")

    reproduced = resolved != TRIAL_V1 and probe.status_code == 404
    print("RESULT:", "reproduced" if reproduced else "not reproduced")
    return 0 if reproduced else 1


if __name__ == "__main__":
    sys.exit(main())
