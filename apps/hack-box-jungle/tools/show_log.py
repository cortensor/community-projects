"""Summarize a log written by measure_proxy.py."""

import json
import sys

for index, line in enumerate(open(sys.argv[1], encoding="utf-8")):
    row = json.loads(line)
    request = row["request"]
    choice = request.get("tool_choice")
    choice = choice["function"]["name"] if isinstance(choice, dict) else choice
    names = [t["function"]["name"] for t in request.get("tools", [])]
    print(f"#{index} {request['model']} {row['seconds']}s http {row['code']} choice={choice} tools={names}")
    try:
        reply = json.loads(row["reply"])["choices"][0]
        calls = [(c["function"]["name"], c["function"]["arguments"][:500]) for c in reply["message"].get("tool_calls") or []]
        print("   ", reply["finish_reason"], repr(reply["message"].get("content"))[:300], calls)
    except (KeyError, ValueError, IndexError):
        print("   ", row["reply"][:300])
