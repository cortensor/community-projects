"""provider_config_overrides of the default model connection are not used.

The config that "openminion setup" writes has a value in two places: providers.openai, and the
provider_config_overrides of the agent's model connection, which is marked "default": true.
When the two differ, the provider wins. So a setting written only in the connection does nothing.

Two servers on localhost show it: A is written in the connection, B in the provider.

No key or network needed:  python docs/repros/default_connection_overrides_ignored.py
"""

import json

from _scripted import new_config, point_at, serve
from openminion import Agent, __version__

to_a, to_b = [], []
answer = lambda request: {"role": "assistant", "content": "4"}  # noqa: E731
a, b = serve(answer, to_a), serve(answer, to_b)
path, config = new_config()
point_at(config, a, provider=False)   # the connection says A
point_at(config, b, connection=False)  # the provider says B
for agent in config["agents"].values():
    for name, link in agent.get("model_connections", {}).items():
        print(f"connection {name!r}: default={link.get('default')}, its base_url is server A")
path.write_text(json.dumps(config), "utf-8")

print("openminion", __version__)
try:
    with Agent(config_path=str(path), name="comparer", instructions="Answer with one number.") as agent:
        agent.run("Which number comes after 3?", timeout_seconds=60)
except Exception as problem:  # the answer of the turn does not matter here, only where the requests went
    print("(the turn ended with", type(problem).__name__ + ")")
print(f"requests to A (the connection): {len(to_a)}")
print(f"requests to B (the provider):   {len(to_b)}")
