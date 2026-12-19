"""#478 Freshness/grounding guard requires no live evidence for news/finance/regulation/shopping/sports domains.

Bug signal: verify_freshness_answer(news contract, require_live_data, ActionResult with only a stale
memory_ref) returns [] (passes). Fixed: it returns a missing live-data evidence reason.
Source: written from issue text.
Not in the matrix: this title bug was left unapproved by the maintainer; the label tracks #796 (checks/478.py).
"""
import sys
import traceback


def _crash(t, v, tb):  # crash = could not run (exit 3), never a false BUG
    traceback.print_exception(t, v, tb)
    sys.stdout.flush()
    sys.stderr.flush()
    import os as _os
    _os._exit(3)


sys.excepthook = _crash

from openminion.modules.brain.runtime.verification.policy import verify_freshness_answer
from openminion.modules.brain.schemas import ActionResult, FreshnessContract, FreshnessObligations

reasons = verify_freshness_answer(
    contract=FreshnessContract(domain="news", time_sensitive=True, needs_live_data=True),
    obligations=FreshnessObligations(require_live_data=True),
    answer="Here are today's headlines.",
    action_result=ActionResult(command_id="cmd-1", status="success", memory_refs=["stale-memory-rec-1"]),
)
if not reasons:
    print("BUG: news answer backed only by a stale memory_ref passed verification (reasons=[])")
    sys.exit(1)
print(f"FIXED: reasons={reasons}")
sys.exit(0)
