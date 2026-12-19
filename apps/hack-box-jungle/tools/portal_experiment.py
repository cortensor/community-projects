"""Ask Cortensor Portal the same thing in different shapes, without OpenMinion.

CORTENSOR_API_KEY=... python tools/portal_experiment.py runs/bench/log.jsonl runs/portal.jsonl 3
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request

URL = "https://api.cortensor.app/v1/chat/completions"
LOG = [json.loads(line) for line in open(sys.argv[1], encoding="utf-8")]
OUT = open(sys.argv[2], "a", buffering=1, encoding="utf-8")
TIMES = int(sys.argv[3])

first = next(r["request"] for r in LOG if r["request"]["model"] == "oss-20b" and "read_code" in str(r["request"]["tools"]))
forced = next(r["request"] for r in LOG if r["request"]["model"] == "oss-20b" and "submit_output" in str(r["request"]["tools"]))

READ = {"type": "function", "function": {
    "name": "read_code", "description": "Read numbered lines of the file.",
    "parameters": {"type": "object", "additionalProperties": False, "required": ["first_line", "last_line"],
                   "properties": {"first_line": {"type": "integer"}, "last_line": {"type": "integer"}}},
}}
SUBMIT = {"type": "function", "function": {
    "name": "submit_review", "description": "Record the decision.",
    "parameters": {"type": "object", "additionalProperties": False, "required": ["verdict", "severity", "reason", "fix"],
                   "properties": {"verdict": {"type": "string", "enum": ["real", "false_alarm", "needs_human"]},
                                  "severity": {"type": "string", "enum": ["critical", "high", "medium", "low"]},
                                  "reason": {"type": "string"}, "fix": {"type": "string"}}},
}}
CODE = "1: import requests\n2: \n3: def get(u):\n4:     return requests.get(u, verify=False, timeout=5)"
ASK = [{"role": "system", "content": "You are a security reviewer. Decide if the finding is real. Always answer with submit_review."},
       {"role": "user", "content": f"Bandit B501: verify=False disables certificate checks. app.py, line 4.\n{CODE}"}]

loose = json.loads(json.dumps(forced))
loose["tool_choice"] = "auto"
shapes = {
    "hello": {"model": "oss-20b", "messages": [{"role": "user", "content": "Say ok."}], "max_tokens": 60},
    "openminion first call": first,
    "openminion forced schema": forced,
    "forced schema, tool_choice auto": loose,
    "our question, small": {"model": "oss-20b", "messages": ASK, "tools": [SUBMIT]},
    "our question, small, low reasoning": {"model": "oss-20b", "messages": ASK, "tools": [SUBMIT], "reasoning_effort": "low"},
}
for turn in range(TIMES):
    for name, body in shapes.items():
        started = time.time()
        request = urllib.request.Request(URL, json.dumps(body).encode(), {
            "Content-Type": "application/json", "User-Agent": "portal-experiment",
            "Authorization": "Bearer " + os.environ["CORTENSOR_API_KEY"],
        })
        try:
            with urllib.request.urlopen(request, timeout=440) as reply:
                code, text = reply.status, reply.read().decode()
        except urllib.error.HTTPError as exc:
            code, text = exc.code, exc.read().decode("utf-8", "replace")
        except OSError as exc:
            code, text = 0, str(exc)
        OUT.write(json.dumps({"turn": turn, "shape": name, "seconds": round(time.time() - started, 1), "code": code, "bytes": len(json.dumps(body)), "reply": text}) + "\n")
