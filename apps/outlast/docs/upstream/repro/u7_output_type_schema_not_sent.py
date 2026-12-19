# Agent(output_type=Model) sends no schema to the model; the reply is only validated afterwards.
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from openminion import Agent, AgentOutputValidationError
from pydantic import BaseModel

seen = []  # raw bodies of every model request


class Out(BaseModel):
    zzfield: str


class StubModel(BaseHTTPRequestHandler):  # offline OpenAI-compatible endpoint; always says "hello"
    def do_POST(self):
        seen.append(self.rfile.read(int(self.headers["Content-Length"])).decode())
        self.wfile.write(b'HTTP/1.0 200 OK\r\n\r\n{"choices": [{"message": {"content": "hello"}}]}')


stub = HTTPServer(("127.0.0.1", 0), StubModel)
threading.Thread(target=stub.serve_forever, daemon=True).start()
with tempfile.TemporaryDirectory() as home:  # isolated OPENMINION_HOME pointed at the stub
    os.environ.update(OPENMINION_HOME=home, OPENAI_COMPATIBLE_API_KEY="offline")
    cli = [sys.executable, "-m", "openminion", "setup", "--provider", "custom-openai-compatible"]
    cli += ["--model", "stub", "--no-chat", "--base-url", f"http://127.0.0.1:{stub.server_port}/v1"]
    subprocess.run(cli, capture_output=True, check=True)
    try:
        with Agent(instructions="Be brief.", output_type=Out) as agent:
            agent.run("say hi")
    except AgentOutputValidationError as exc:
        print("raised:", str(exc).splitlines()[0])
    for needle in ("Be brief.", "response_format", "json_schema", "zzfield"):
        print(f"requests containing {needle!r}: {sum(needle in r for r in seen)} of {len(seen)}")
