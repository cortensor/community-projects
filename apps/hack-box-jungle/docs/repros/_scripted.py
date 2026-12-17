"""A model on localhost that says what a script tells it to. Used by the repros in this folder.

No key and no network. It speaks the OpenAI chat format, which is what the cortensor-portal preset uses.
"""

import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def serve(answer, seen):
    """Start a server. ``answer(request)`` returns the assistant message. Every request is kept in ``seen``."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append(request)
            message = answer(request)
            body = json.dumps({
                "id": "x", "object": "chat.completion", "created": 0, "model": "scripted",
                "choices": [{"index": 0, "message": message, "finish_reason": "tool_calls" if message.get("tool_calls") else "stop"}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            }).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}/v1"


def call(name, arguments):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": "call_1", "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}
    ]}


def new_config():
    """The config that ``openminion setup --provider cortensor-portal`` writes, in a folder of its own."""

    folder = Path(tempfile.mkdtemp(prefix="openminion-repro-"))
    os.environ |= {"CORTENSOR_API_KEY": "not-a-real-key", "OPENMINION_HOME": str(folder / "home"), "OPENMINION_DATA_ROOT": str(folder / "data")}
    path = folder / "agents.json"
    subprocess.run(
        [sys.executable, "-m", "openminion", "--config", str(path), "setup", "--provider", "cortensor-portal", "--model", "gemma4", "--no-chat"],
        check=True, capture_output=True,
    )
    return path, json.loads(path.read_text("utf-8"))


def point_at(config, address, *, provider=True, connection=True):
    """Write the address of a server in the provider, in the model connection of each agent, or in both."""

    if provider:
        config["providers"]["openai"]["base_url"] = address
    if connection:
        for agent in config["agents"].values():
            for link in agent.get("model_connections", {}).values():
                link["provider_config_overrides"]["base_url"] = address
