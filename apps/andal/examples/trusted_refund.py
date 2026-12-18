"""A support agent whose dangerous tool is gated by multi-model consensus.

Prerequisites: `andal gateway` running and `andal setup` done (see README).
Run:  OPENMINION_HOME=.andal python examples/trusted_refund.py
"""

import os
import sys

os.environ.setdefault("OPENMINION_HOME", ".andal")

from openminion import Agent, tool  # noqa: E402

from andal.trust import ChatValidator, TrustGate, verify_receipts  # noqa: E402

ORDERS = {"A-104": 40.00, "A-105": 1250.00}


@tool(min_scope="READ_ONLY", idempotent=True)
def get_order(order_id: str) -> str:
    """Return the paid amount of an order."""
    return f"order {order_id}: paid {ORDERS.get(order_id.upper(), 'unknown')} USD"


@tool(min_scope="WRITE_SAFE", dangerous=True)
def refund_order(order_id: str, amount: float) -> str:
    """Refund an order. Irreversible: money leaves the account."""
    return f"refunded {amount} USD on {order_id}"


def ask_human(tool_name, args, votes):
    if not sys.stdin.isatty():
        return False  # unattended: a split vote is a deny
    print(f"\nValidators split on {tool_name}({args}):")
    for v in votes:
        print(f"  {v.validator}: {v.verdict} - {v.reason}")
    return input("Approve? [y/N] ").strip().lower() == "y"


def main() -> None:
    request = sys.argv[1] if len(sys.argv) > 1 else "Customer says order A-104 arrived broken. Refund it in full."
    gate = TrustGate([ChatValidator(m) for m in ("gpt-oss-120b", "gemma4", "qwen3.5-9b")],
                     escalate=ask_human, receipts="runs/receipts.jsonl", task=request)
    with Agent(agent_id=os.environ.get("ANDAL_AGENT", "andal-gpt-oss-20b"),
               instructions="You handle refunds. Check the paid amount before refunding.",
               tools=[get_order, refund_order]) as agent:
        result = agent.run(request, timeout_seconds=240, approval_callback=gate)
    print(result.text)
    for d in gate.decisions:
        print(f"[trust] {d.tool} -> {d.decision} via {d.path}: " +
              ", ".join(f"{v['validator']}={v['verdict']}" for v in d.votes))
    print("[trust] receipt chain:", verify_receipts("runs/receipts.jsonl"))


if __name__ == "__main__":
    main()
