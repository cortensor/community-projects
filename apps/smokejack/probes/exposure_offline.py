"""Offline (no model call) probe of #248 root cause + workarounds on openminion 0.1.4."""
from openminion import APIRuntime, Agent, Handoff, tool
from openminion.modules.tool.exposure import ToolExposureProfile


@tool
def lookup_order(order_id: str) -> str:
    """Look up an order status."""
    return f"order {order_id}: ready"


@tool(name="plugin.lookup_order2", description="Look up an order status.")
def lookup_order2(order_id: str) -> str:
    return f"order {order_id}: ready"


rt = APIRuntime.from_config_path(None)
try:
    reg = rt.tools
    exp = reg.exposure_service
    print("registry type:", type(reg).__name__, "exposure:", type(exp).__name__)
    child = Agent(name="researcher", runtime=rt, instructions="x")
    parent = Agent(runtime=rt, tools=[lookup_order, lookup_order2], handoffs=[Handoff(target=child)])
    with reg.temporary_registration_lock:
        names = parent._register_tools_for_run(reg)
        print("registered:", names)
        for n in names:
            d = exp.decide(n, session_id="s1")
            print(" decide", n, d.state, d.reason_code)
        # workaround: register a default-active exposure profile for the plain tool
        exp.register_profiles([ToolExposureProfile(
            profile_id="smokejack_user_tools", title="Smokejack tools",
            summary="caller-supplied tools", tool_names=frozenset({"lookup_order", "transfer_to_researcher"}),
            default_active=True)])
        for n in names:
            d = exp.decide(n, session_id="s1")
            print(" after-profile", n, d.state, d.reason_code)
        parent._unregister_tools(reg, names)
finally:
    rt.close()
