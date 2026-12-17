"""OpenMinion: turns that stop unfinished report run_state="completed".

Case "same": the model repeats one tool call. The turn ends with "closure
judgment unavailable; turn marked unverified and stopped" and
metadata["brain_status"] is "error".
Case "varied": the model varies the call. The turn ends at its iteration budget,
asking "Continue for up to 12 more iterations? (y/n)", and brain_status is
"waiting_user".
In both, AgentRunResult.run_state is "completed", so a caller that checks
run_state treats unfinished work as done.

Self-contained: a local OpenAI-compatible server plays a model that keeps
calling a read-only tool. No network and no real key. Runs in a few seconds.
Usage: python run_state_unfinished.py [same|varied]   (with openminion installed)
"""

import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


CASE = sys.argv[1] if len(sys.argv) > 1 else "same"


class FakeModel(BaseHTTPRequestHandler):
    calls = 0

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeModel.calls += 1
        names = [t.get("function", {}).get("name") for t in body.get("tools") or []]
        if "ping" in names:  # the agent's own turn: always call the tool again
            args = json.dumps({"n": FakeModel.calls if CASE == "varied" else 0})
            call = {"id": f"c{FakeModel.calls}", "type": "function",
                    "function": {"name": "ping", "arguments": args}}
            msg = {"role": "assistant", "content": None, "tool_calls": [call]}
        else:  # OpenMinion's internal helper requests
            msg = {"role": "assistant", "content": "{}"}
        out = json.dumps({
            "id": f"r{FakeModel.calls}", "object": "chat.completion", "created": 0,
            "model": "fake",
            "choices": [{"index": 0, "message": msg,
                         "finish_reason": "tool_calls" if "tool_calls" in msg else "stop"}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


server = ThreadingHTTPServer(("127.0.0.1", 0), FakeModel)
threading.Thread(target=server.serve_forever, daemon=True).start()

home = tempfile.mkdtemp()
os.environ.update(OPENMINION_HOME=home, OPENAI_API_KEY="dummy", NO_PROXY="127.0.0.1")
subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "openai"],
               check=True, capture_output=True)
config = os.path.join(home, ".openminion", "agents.json")
data = json.load(open(config))
data["providers"]["openai"].update(
    base_url=f"http://127.0.0.1:{server.server_address[1]}/v1", model="fake"
)
json.dump(data, open(config, "w"))

import openminion  # noqa: E402
from openminion import Agent, tool  # noqa: E402


@tool(name="ping", description="Returns pong.", min_scope="READ_ONLY", idempotent=True)
def ping(n: int) -> str:
    return "pong"


agent = Agent(instructions="Call ping until told to stop.", tools=[ping], config_path=config)
result = agent.run("Keep calling ping.", timeout_seconds=120)
meta = result.metadata or {}
print("openminion", openminion.__version__, "case:", CASE)
print("run_state:", result.run_state)
print("brain_status:", meta.get("brain_status"), "| brain_working_status:", meta.get("brain_working_status"))
print("text:", " ".join(str(result.text).split())[:160])
