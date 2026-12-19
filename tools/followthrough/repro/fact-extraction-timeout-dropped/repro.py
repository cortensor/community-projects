"""Auto fact extraction's timeout_seconds never reaches its provider request.

No network, no key. A local OpenAI-compatible server is slow (SLOW s) only on the fact-extraction request
and answers every request with HTTP 503 (the Cortensor Portal's own `router_capacity_full` body). The agent
uses the Cortensor identity, so OpenMinion sends each request once. The script prints when each request
arrived and how long it was held, with fact extraction on (timeout_seconds=5) and off, and the SDK's own record of the hints it dropped.

Run: uv run python repro/fact-extraction-timeout-dropped/repro.py [SLOW]  (or PYTHONPATH=src python repro.py from an openminion checkout)
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import openminion
from openminion import Agent, APIRuntime
from openminion.base.config import AgentProfileConfig, OpenMinionConfig, save_config

SLOW = float(sys.argv[1]) if len(sys.argv) > 1 else 45.0
TURN = 120
LIMIT = 5  # brain.auto_fact_extraction.timeout_seconds (default 20)
BODY = json.dumps({"error": {"message": "Router capacity is temporarily full. Please retry shortly.",
                             "type": "server_error", "param": None, "code": "router_capacity_full"}}).encode()
SEEN: list[dict] = []
T0 = [0.0]


class Portal(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        arrived = time.monotonic() - T0[0]
        raw = self.rfile.read(int(self.headers["Content-Length"]))
        afe = b"UserMessageCandidateReport" in raw
        held = SLOW if afe else 0.0
        time.sleep(held)
        try:
            self.send_response(503)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(BODY)))
            self.end_headers()
            self.wfile.write(BODY)
            answered = True
        except OSError:
            answered = False
        SEEN.append({"at_s": round(arrived, 1), "fact_extraction": afe, "held_s": held, "client_still_waiting": answered})

    def log_message(self, *_a: object) -> None:
        pass


def run(afe_enabled: bool, port: int) -> str:
    SEEN.clear()
    root = Path(tempfile.mkdtemp())
    config = OpenMinionConfig()
    config.agents = {"openminion": AgentProfileConfig(name="openminion", provider="openai", default_channel="console")}
    config.default_agent = "openminion"
    config.providers.openai.api_key_env = "FAKE_KEY"
    config.providers.openai.base_url = f"http://127.0.0.1:{port}/v1"
    config.providers.openai.model = "oss-20b"
    config.providers.openai.provider_identity = {"transport_adapter": "openai_chat",
                                                 "wire_protocol_family": "openai_chat_completions",
                                                 "service_vendor": "cortensor", "model_family": "gpt"}
    config.runtime.process_mode = "single-process"
    config.runtime.daemon_auto_start = False
    config.storage.path = str(root / "state.db")
    save_config(config, str(root / "agents.json"))
    data = json.loads((root / "agents.json").read_text())
    data.setdefault("brain", {})["auto_fact_extraction"] = {"enabled": afe_enabled, "timeout_seconds": LIMIT}
    (root / "agents.json").write_text(json.dumps(data))
    runtime = APIRuntime.from_config_path(str(root / "agents.json"), home_root=root, data_root=root / "data")
    T0[0] = time.monotonic()
    try:
        Agent(runtime=runtime).run("Please record that the build fails on save.", timeout_seconds=TURN)
        outcome = "completed"
    except Exception as exc:  # noqa: BLE001
        outcome = type(exc).__name__
    finally:
        runtime.close()
    took = time.monotonic() - T0[0]
    dropped = []
    for db in root.rglob("*.db"):
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            rows = con.execute("select payload_json from session_events where event_type = 'context.phase_hints.filtered'").fetchall()
        except sqlite3.Error:
            rows = []
        con.close()
        dropped += [json.loads(r[0]) for r in rows]
    shutil.rmtree(root, ignore_errors=True)
    for event in dropped:
        print(f"    context.phase_hints.filtered purpose={event.get('purpose')} dropped_keys={event.get('dropped_keys')}")
    return f"{outcome} after {took:.1f} s"


def main() -> int:
    os.environ["FAKE_KEY"] = "not-a-real-key"
    server = ThreadingHTTPServer(("127.0.0.1", 0), Portal)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"openminion {openminion.__version__}, extraction request held {SLOW:.0f} s, "
          f"auto_fact_extraction.timeout_seconds={LIMIT}, turn timeout {TURN} s")
    seen = {}
    for enabled in (True, False):
        outcome = run(enabled, server.server_port)
        seen[enabled] = list(SEEN)
        print(f"auto_fact_extraction.enabled={enabled}: turn {outcome}")
        for row in SEEN:
            print("   ", row)
    server.shutdown()
    control_ok = (not any(r["fact_extraction"] for r in seen[False])
                  and any(not r["fact_extraction"] for r in seen[False]))
    if not control_ok:
        print("control failed: with extraction off, expected one agent request and no extraction request")
        return 2
    agent = [r["at_s"] for r in seen[True] if not r["fact_extraction"]]
    waited = agent[0] if agent else TURN
    if waited > LIMIT + 10:
        print(f"finding present: the agent's own request started {waited:.1f} s into the turn, "
              f"after a {LIMIT} s extraction limit")
        return 0
    print(f"fixed: the agent's own request started {waited:.1f} s into the turn")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
