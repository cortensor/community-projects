"""The system prompt tells the model to call tools that the request does not offer.

With Agent(tools=[one_tool]) the request offers one function. The system prompt of the same request
says "Use respond(answer=..., freshness=...)" and lists a dozen "enabled_tools". A model that obeys
the prompt calls respond, and the turn fails.

No key or network needed:  python docs/repros/prompt_names_tools_not_offered.py
"""

import json

from _scripted import call, new_config, point_at, serve
from openminion import Agent, ProviderError, __version__, tool

seen = []


def answer(request):
    """Our model does what the prompt says: for a direct answer it calls respond."""

    offered = [entry["function"]["name"] for entry in request.get("tools", [])]
    if offered == ["submit_output"]:  # a small call that OpenMinion makes by itself, before the main one
        return call("submit_output", {"items": []})
    return call("respond", {"answer": "4", "freshness": {"confidence": 1.0}})


address = serve(answer, seen)
path, config = new_config()
point_at(config, address)
path.write_text(json.dumps(config), "utf-8")


@tool(min_scope="READ_ONLY", idempotent=True)
def submit_number(number: int) -> str:
    """Send the number."""
    return "ok"


print("openminion", __version__)
try:
    with Agent(config_path=str(path), name="comparer", instructions="Answer with one number.", tools=[submit_number]) as agent:
        result = agent.run("Which number comes after 3?", timeout_seconds=60)
    print("the turn ended with:", repr(result.text)[:200])
except ProviderError as problem:
    print("the turn failed with ProviderError:", str(problem)[:200])

names = lambda request: [entry["function"]["name"] for entry in request.get("tools", [])]  # noqa: E731
main = next(request for request in seen if names(request) != ["submit_output"])
offered = names(main)
prompt = "\n".join(str(m["content"]) for m in main["messages"] if m["role"] == "system")
print("functions offered in the main request:", offered)
print("the system prompt of that request says 'Use respond(':", "respond(" in prompt)
print("it says 'Use the clarify tool':", "clarify tool" in prompt)
start = prompt.find("enabled_tools")
print("the system prompt lists:", " ".join(prompt[start:start + 220].split()) if start >= 0 else "(no enabled_tools line)")
