"""@tool called as a function drops its options, and tool(fn, name=...) returns the wrapper."""
from openminion import Agent, tool


def risky(path: str) -> dict:
    """Delete a path."""
    return {"status": "deleted"}


a = tool(risky, dangerous=True, min_scope="POWER_USER")
print("tool(fn, dangerous=True, min_scope='POWER_USER') ->", a.tool_decl.dangerous, a.tool_decl.min_scope,
      "(both options were dropped)")


def risky2(path: str) -> dict:
    """Delete a path."""
    return {"status": "deleted"}


b = tool(risky2, name="risky_two", dangerous=True)
print("tool(fn, name='risky_two') returns:", getattr(b, "__name__", b), "- not the decorated function")
try:
    Agent(tools=[b])
except TypeError as exc:
    print("Agent(tools=[b]) ->", type(exc).__name__, exc)
