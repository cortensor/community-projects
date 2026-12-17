"""Repro 4: the freshness refusal text shown to users is malformed.

When the classifier marks a request as needing live data and no tool ran, the user
sees build_freshness_failure_message(): the reason sentence ends with a period and the
template adds ". " after it, the reason starts with a capital mid-sentence, and the
internal domain name ("general") is shown to the user.

Run: uv run python repros/repro_4_freshness_message.py   (no network, no model)
Exit code 0 means it reproduced.
"""

from __future__ import annotations

import sys

from openminion.modules.brain.runtime.verification.policy import (
    build_freshness_failure_message,
    verify_freshness_answer,
)
from openminion.modules.brain.schemas.freshness import FreshnessContract, FreshnessObligations


def main() -> int:
    contract = FreshnessContract(time_sensitive=True, needs_live_data=True)
    obligations = FreshnessObligations(require_live_data=True)
    reasons = verify_freshness_answer(contract=contract, obligations=obligations, answer="", action_result=None)
    message = build_freshness_failure_message(contract=contract, reasons=reasons)
    print(message)
    reproduced = ".. " in message or "because Missing" in message
    print("RESULT:", "reproduced" if reproduced else "not reproduced")
    return 0 if reproduced else 1


if __name__ == "__main__":
    sys.exit(main())
