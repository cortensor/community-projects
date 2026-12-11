"""S5 skills: after `skill ingest` + `skill admit` in OPENMINION_HOME, is the skill visible to an Agent turn?"""
import json
import os
import sys

from openminion import Agent

home = os.environ["OPENMINION_HOME"]


def find(obj, needle, path="", hits=None):
    hits = [] if hits is None else hits
    if isinstance(obj, dict):
        for k, v in obj.items():
            find(v, needle, f"{path}.{k}", hits)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            find(v, needle, f"{path}[{i}]", hits)
    elif isinstance(obj, str) and needle in obj:
        hits.append((path, obj[:120]))
    return hits


for msg in ("Review this diff.", "Use the hallmarked-code-review skill to review this diff."):
    with Agent(session_id="s5") as agent:
        r = agent.run(msg)
    state = r.run_state if isinstance(r.run_state, dict) else getattr(r.run_state, "__dict__", {})
    dumped = json.loads(json.dumps(state, default=str))
    print(json.dumps({"message": msg, "run_state_keys": sorted(dumped)[:30],
                      "skill_hits": find(dumped, "hallmarked")[:5], "text": r.text[:100]}))
