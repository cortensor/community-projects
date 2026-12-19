# Model requests per Agent.run turn, counted at an offline OpenAI-compatible stub (no network).
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from openminion import Agent

FRESH = {"domain": "general", "time_sensitive": False, "needs_live_data": False}
FRESH |= {"needs_sources": False, "needs_exact_date": False, "answer_mode": "local_only"}
MODES = {"A": "entry reply: plain text; classifier reply: plain text (schema-invalid)"}
MODES |= {"B": "entry reply: plain text; classifier reply: valid submit_output call"}
MODES |= {"C": "entry reply: respond(answer, freshness) tool call"}
SHORT, LONG = "say hi", "the nightly build failed twice, then passed"
seen, mode = [], ["A"]


def kind(request):  # name a request by what is on the wire
    system = request["messages"][0]["content"]
    if request["tool_choice"] == "auto":
        return "entry"
    if "freshness-routing classifier" not in system:
        return "fact_extraction"
    return "freshness_classify" + ("(repair)" if "previous response did not" in system else "")


def call(name, arguments):
    function = {"name": name, "arguments": json.dumps(arguments)}
    return {"content": None, "tool_calls": [{"id": "c1", "type": "function", "function": function}]}


def reply(request):  # the scripted model
    what = kind(request)
    if what == "fact_extraction":
        return call("submit_output", {"items": []})
    if what == "entry" and mode[0] == "C":
        return call("respond", {"answer": "hi", "freshness": FRESH})
    if what.startswith("freshness") and mode[0] == "B":
        return call("submit_output", {**FRESH, "confidence": 0.9})
    return {"content": "hi"}


class StubModel(BaseHTTPRequestHandler):
    def do_POST(self):
        seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        body = json.dumps({"choices": [{"message": reply(seen[-1])}]})
        self.wfile.write(b"HTTP/1.0 200 OK\r\n\r\n" + body.encode())


def measure(label, message):  # one fresh-session turn per reply shape
    turns = {}
    for mode[0], description in MODES.items():
        seen.clear()
        with Agent(instructions="Be brief.", session_id=f"s{time.time_ns()}") as agent:
            metadata = agent.run(message).metadata
        counts = json.loads(metadata["llm_call_counts_by_purpose"])
        counts = {purpose: n for purpose, n in counts.items() if n}
        print(f"{label} | {description}")
        print(f"   {len(seen)} requests on the wire: {', '.join(kind(r) for r in seen)}")
        print(f"   llm_calls_count={metadata['llm_calls_count']} by purpose: {counts}")
        turns[mode[0]] = list(seen)
    return turns


stub = HTTPServer(("127.0.0.1", 0), StubModel)
threading.Thread(target=stub.serve_forever, daemon=True).start()
with tempfile.TemporaryDirectory() as home:  # isolated OPENMINION_HOME pointed at the stub
    os.environ.update(OPENMINION_HOME=home, OPENAI_COMPATIBLE_API_KEY="offline")
    cli = [sys.executable, "-m", "openminion", "setup", "--provider", "custom-openai-compatible"]
    cli += ["--model", "stub", "--no-chat", "--base-url", f"http://127.0.0.1:{stub.server_port}/v1"]
    subprocess.run(cli, capture_output=True, check=True)
    measure(f"{len(SHORT):>2}-char message", SHORT)
    turns = measure(f"{len(LONG):>2}-char message", LONG)
    print(f"requests of the {len(LONG)}-char turn, first reply shape, in chars of JSON:")
    for request in turns["A"]:
        system = sum(len(m["content"]) for m in request["messages"] if m["role"] == "system")
        tools = {t["function"]["name"]: len(json.dumps(t)) for t in request["tools"]}
        print(f"   {kind(request):<26} total={len(json.dumps(request)):>5} system={system:>5}")
        print(f"      tool schemas={len(json.dumps(request['tools'])):>5} {tools}")
    config = Path(home, ".openminion", "agents.json")  # control: change one setting
    settings = json.loads(config.read_text())
    settings.setdefault("brain", {})["auto_fact_extraction"] = {"enabled": False}
    config.write_text(json.dumps(settings))
    measure(f"{len(LONG)}-char message, brain.auto_fact_extraction.enabled=false", LONG)
