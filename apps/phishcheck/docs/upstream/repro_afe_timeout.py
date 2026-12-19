"""Repro: auto fact extraction's timeout_seconds never reaches the LLM request (openminion 0.1.27, echo provider, no key)."""
import json, sqlite3
from openminion import Agent
from openminion.modules.brain.adapters.llm import request as req

seen = []
orig = req._request_metadata
def spy(*, purpose, context, hints, mode_name):
    md = orig(purpose=purpose, context=context, hints=hints, mode_name=mode_name)
    seen.append((purpose, md.get("timeout_seconds")))
    return md
req._request_metadata = spy

with Agent(instructions="Answer briefly.", session_id="afe-timeout-repro") as agent:
    agent.run("Please remember that my favourite colour is green.")

db = sqlite3.connect(".openminion/telemetry/telemetry.db")
for (data,) in db.execute("select data from events where event_type='context.phase_hints.filtered'"):
    d = json.loads(data)
    if d.get("purpose") == "reflect":
        print("phase_hints.filtered (reflect) dropped:", d["dropped_keys"])
print("request metadata timeout_seconds by purpose:", seen)
