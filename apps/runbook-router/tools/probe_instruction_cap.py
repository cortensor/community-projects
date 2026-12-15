"""Measure how much agent instruction text actually reaches the provider.

The SDK composes an identity block from ``Agent(instructions=...)`` and cuts it
silently with a ``...[truncated]`` marker. This probe binary-searches the cut
point with a unique tail marker, so the number in FINDINGS.md is measured rather
than guessed.

    python tools/probe_instruction_cap.py
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from runbook_router.capture_proxy import CaptureProxy  # noqa: E402
from runbook_router.model import SDKAgentModel  # noqa: E402
from runbook_router.sdk import SkillSDK  # noqa: E402

TAIL = "<<TAILMARKER-7f3c>>"


def _system_text(proxy: CaptureProxy) -> str:
    """All system text the provider saw in this turn, in call order."""

    chunks: list[str] = []
    for record in proxy.store.records:
        for message in record.body.get("messages", []):
            if message.get("role") == "system":
                chunks.append(str(message.get("content")))
    return "\n".join(chunks)


def probe(size: int, sdk: SkillSDK) -> tuple[bool, int]:
    os.environ.setdefault("USER", "runbook-router")
    os.environ.setdefault("LOGNAME", os.environ["USER"])
    with CaptureProxy(mode="fixture") as proxy:
        # The config must point at *this* proxy: a stale base_url means the
        # runtime fails before any request is recorded.
        config_path = sdk.ensure_config(base_url=proxy.base_url, model="fixture-model")
        model = SDKAgentModel(
            config_path=config_path,
            session_id=f"probe-{size}",
            output_type=None,
            tools=[],
        )
        instructions = "A" * size + TAIL
        try:
            model.reply(system=instructions, user="probe")
        except Exception:  # noqa: BLE001 - the reply shape does not matter here
            pass
        system = _system_text(proxy)
    identity = system.split("[IDENTITY]", 1)[-1]
    present = TAIL in identity
    return present, len(identity)


def main() -> int:
    sdk = SkillSDK(ROOT / ".rr" / "openminion")
    low, high = 500, 12000
    best_ok = 0
    best_observed = 0
    while low <= high:
        middle = (low + high) // 2
        present, observed = probe(middle, sdk)
        print(f"  instructions={middle:6d} tail_present={present} identity_chars={observed}")
        if present:
            best_ok = middle
            best_observed = observed
            low = middle + 1
        else:
            high = middle - 1
    payload = {
        "max_instructions_chars_with_tail_present": best_ok,
        "identity_block_chars_at_limit": best_observed,
        "note": "the SDK inserts '[truncated]' and drops the rest without any run-level warning",
    }
    out = ROOT / "bench" / "results" / "instruction-cap.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
