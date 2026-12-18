"""A deliberately broken OpenMinion agent: input for `andal lint examples/lint_demo` (andal demo).

Every line marked TRAP is a mistake we hit or saw in other Hackathon #5 projects. Each one
passes `import` and only fails later, at run time.
"""

from openminion import Agent, tool


@tool(min_scope="read_only", idempotent=True)  # TRAP: lowercase scope crashes the turn (openminion#1287)
def lookup_order(order_id: str) -> str:
    """Return the order status."""
    return f"order {order_id}: shipped"


@tool(min_scope="WRITE_SAFE", dangerous=True)  # TRAP: dangerous, but no approval_callback below
def refund_order(order_id: str, amount: float, *notes) -> str:  # TRAP: *notes is dropped from the schema
    """Refund an order."""
    return f"refunded {amount} on {order_id}"


with Agent(instructions="You handle refunds.", tools=[lookup_order, refund_order]) as agent:
    print(agent.run("Refund A-104 in full.").text)
