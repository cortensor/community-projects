"""The OpenMinion README quick-start agent, used as FlakeScope's probe target.

FlakeScope runs it with the working directory set to a fresh run folder that
holds .openminion/agents.json.
"""

from openminion import Agent, ProviderError, tool


@tool(min_scope="READ_ONLY", idempotent=True)
def lookup_order(order_id: str) -> str:
    """Look up an order's status."""
    return f"order {order_id}: ready"


try:
    with Agent(
        instructions="Answer briefly.",
        tools=[lookup_order],
        session_id="order-probe",
        config_path=".openminion/agents.json",
    ) as agent:
        print(agent.run("Check order A-104").text)
except ProviderError as exc:
    print("provider failed:", exc)
    raise SystemExit(1)
