# A model that writes the arguments of the `respond` tool as its reply gets the whole object back as the answer.
import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from openminion import Agent, AgentOutputValidationError
from pydantic import BaseModel

FRESHNESS = {"domain": "general", "time_sensitive": False, "needs_live_data": False, "needs_sources": False,
             "needs_exact_date": False, "answer_mode": "local_only", "confidence": 0.9}
mode = {"as_text": True, "answer": ""}
kinds = []  # which request each one was, in order


class Word(BaseModel):
    word: str


class Report(BaseModel):
    events: list[str] = []


class StubModel(BaseHTTPRequestHandler):  # offline OpenAI-compatible endpoint
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        entry = body.get("tool_choice") == "auto"  # the answer request; the other is the forced freshness call
        kinds.append("answer" if entry else "freshness follow-up")
        if entry and mode["as_text"]:
            message = {"role": "assistant", "content": json.dumps({"answer": mode["answer"], "freshness": "local_only"})}
        else:
            name = "respond" if entry else body["tool_choice"]["function"]["name"]
            arguments = {"answer": mode["answer"], "freshness": FRESHNESS} if entry else FRESHNESS
            call = {"id": "call_1", "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}
            message = {"role": "assistant", "content": None, "tool_calls": [call]}
        reply = json.dumps({"choices": [{"index": 0, "message": message, "finish_reason": "stop"}]}).encode()
        self.wfile.write(b"HTTP/1.0 200 OK\r\nContent-Type: application/json\r\n\r\n" + reply)


def turn(answer, as_text, output_type=None):
    mode.update(as_text=as_text, answer=answer)
    kinds.clear()
    how = "written as text  " if as_text else "as a respond call"
    try:
        with Agent(instructions="Be brief.", output_type=output_type) as agent:
            result = agent.run("say hi")
        got = repr(result.text) if output_type is None else f"output={result.output!r}"
    except AgentOutputValidationError as exc:
        got = f"AgentOutputValidationError, raw_text={exc.raw_text!r}"
    print(f"  {how} -> {got}\n  {' ' * len(how)}    requests: {', '.join(kinds)}")


stub = HTTPServer(("127.0.0.1", 0), StubModel)
threading.Thread(target=stub.serve_forever, daemon=True).start()
with tempfile.TemporaryDirectory() as home:  # isolated OPENMINION_HOME pointed at the stub
    os.environ.update(OPENMINION_HOME=home, OPENAI_COMPATIBLE_API_KEY="offline")
    cli = [sys.executable, "-m", "openminion", "setup", "--provider", "custom-openai-compatible"]
    cli += ["--model", "stub", "--no-chat", "--base-url", f"http://127.0.0.1:{stub.server_port}/v1"]
    subprocess.run(cli, capture_output=True, check=True)
    print("1. no output_type; the answer is 'The hens are fine.'")
    turn("The hens are fine.", as_text=False)
    turn("The hens are fine.", as_text=True)
    print("2. output_type=Word (word: str); the answer is the JSON {\"word\": \"hi\"}")
    turn('{"word": "hi"}', as_text=False, output_type=Word)
    turn('{"word": "hi"}', as_text=True, output_type=Word)
    print("3. output_type=Report (events: list[str] = []); the answer is the JSON {\"events\": [\"3 birds died\"]}")
    turn('{"events": ["3 birds died"]}', as_text=False, output_type=Report)
    turn('{"events": ["3 birds died"]}', as_text=True, output_type=Report)
