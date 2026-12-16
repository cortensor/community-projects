"""Stdlib HTTP server: JSON API plus the static desk UI.

Runs are synchronous and can take a minute on a local model, so the
API starts a run in a thread and the UI polls its event log. That also
gives an honest live log instead of a spinner.
"""
from __future__ import annotations

import json
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .agent_runner import RunFailure, run_task
from .ledger import Ledger
from .providers import ROUTES, route_status

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
SAMPLE_TASK = (
    "Payment webhook retries are duplicating orders since Tuesday. "
    "Two merchants affected, error WH-502 in the logs, about $1,400 in "
    "duplicate charges so far. Decide what to do first and who owns it."
)


class App:
    def __init__(self, workdir: str | Path):
        self.workdir = Path(workdir)
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.ledger = Ledger(self.workdir / "ledger.db")
        self.runs: dict[str, dict] = {}
        self.lock = threading.Lock()

    def start_run(self, task: str, route_id: str, options: dict,
                  replay_of: str | None = None) -> str:
        run_key = uuid.uuid4().hex[:12]
        state = {"id": run_key, "status": "running", "events": [],
                 "draft": None, "error": None, "replay_of": replay_of}
        with self.lock:
            self.runs[run_key] = state

        def work():
            try:
                draft = run_task(
                    task, route_id, self.ledger, self.workdir,
                    session_id=options.get("session_id") or None,
                    typed_output=bool(options.get("typed_output")),
                    subagent_review=bool(options.get("subagent_review")),
                    timeout_seconds=float(options.get("timeout_seconds") or 600),
                    on_event=lambda e: state["events"].append(e))
                state["draft"] = draft
                state["status"] = "awaiting-decision"
            except RunFailure as exc:
                state["status"] = "failed"
                state["error"] = {"kind": exc.kind, "message": exc.message}
            except Exception as exc:  # surfaced to the UI, never swallowed
                state["status"] = "failed"
                state["error"] = {"kind": type(exc).__name__, "message": str(exc)}

        threading.Thread(target=work, daemon=True).start()
        return run_key

    def decide(self, run_key: str, decision: str) -> dict:
        with self.lock:
            state = self.runs.get(run_key)
        if not state or state["status"] != "awaiting-decision":
            raise ValueError("that run is not waiting for a decision")
        draft = state["draft"]
        receipt = self.ledger.file_receipt(
            task=draft["task"], route=draft["route"], model=draft["model"],
            session_id=draft["session_id"], run_id=draft["run_id"],
            brief=draft["brief"], tool_log=draft["tool_log"],
            signals=draft["signals"],
            stats={**draft["stats"], "seconds": draft["seconds"],
                   "approvals": draft["approvals"]},
            decision=decision, replay_of=state.get("replay_of"))
        state["status"] = "filed"
        state["receipt"] = receipt
        return receipt


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep the console for run logs
            pass

        def _send(self, code, body, content_type="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _body(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if not length:
                return {}
            try:
                return json.loads(self.rfile.read(length) or b"{}")
            except json.JSONDecodeError:
                return {}

        def do_GET(self):
            parsed = urlparse(self.path)
            path, query = parsed.path, parse_qs(parsed.query)
            if path in ("/", "/index.html"):
                return self._send(200, (WEB_DIR / "index.html").read_bytes(),
                                  "text/html; charset=utf-8")
            if path == "/styles.css":
                return self._send(200, (WEB_DIR / "styles.css").read_bytes(),
                                  "text/css; charset=utf-8")
            if path == "/app.js":
                return self._send(200, (WEB_DIR / "app.js").read_bytes(),
                                  "text/javascript; charset=utf-8")
            if path == "/api/routes":
                return self._send(200, {"routes": [route_status(r) for r in ROUTES.values()],
                                        "sample_task": SAMPLE_TASK})
            if path == "/api/ledger":
                rows = app.ledger.list(query=(query.get("q") or [""])[0],
                                       decision=(query.get("decision") or [""])[0])
                return self._send(200, {"receipts": rows,
                                        "chain": app.ledger.verify_chain()})
            if path.startswith("/api/runs/"):
                state = app.runs.get(path.split("/")[-1])
                if not state:
                    return self._send(404, {"error": "no such run"})
                return self._send(200, state)
            if path.startswith("/api/receipts/") and path.endswith("/export.md"):
                receipt = app.ledger.get(path.split("/")[-2])
                if not receipt:
                    return self._send(404, {"error": "no such receipt"})
                return self._send(200, export_markdown(receipt).encode(),
                                  "text/markdown; charset=utf-8")
            if path.startswith("/api/receipts/"):
                receipt = app.ledger.get(path.split("/")[-1])
                if not receipt:
                    return self._send(404, {"error": "no such receipt"})
                return self._send(200, receipt)
            return self._send(404, {"error": "not found"})

        def do_POST(self):
            path = urlparse(self.path).path
            body = self._body()
            if path == "/api/runs":
                task = (body.get("task") or "").strip()
                route_id = body.get("route") or "ollama"
                if len(task) < 10:
                    return self._send(400, {"error": "Write the task in a sentence or two first."})
                if route_id not in ROUTES:
                    return self._send(400, {"error": f"unknown route {route_id}"})
                status = route_status(ROUTES[route_id])
                if status["needs_key"] and not status["key_present"]:
                    return self._send(400, {"error":
                        f"{status['label']} needs {status['api_key_env']} set in the "
                        f"server environment. Pick another route or set the key and restart."})
                run_key = app.start_run(task, route_id, body)
                return self._send(202, {"run_id": run_key})
            if path.startswith("/api/runs/") and path.endswith("/decision"):
                run_key = path.split("/")[-2]
                decision = body.get("decision")
                if decision not in ("approved", "rejected"):
                    return self._send(400, {"error": "decision must be approved or rejected"})
                try:
                    return self._send(200, app.decide(run_key, decision))
                except ValueError as exc:
                    return self._send(409, {"error": str(exc)})
            if path.startswith("/api/receipts/") and path.endswith("/replay"):
                receipt = app.ledger.get(path.split("/")[-2])
                if not receipt:
                    return self._send(404, {"error": "no such receipt"})
                route_id = body.get("route") or receipt["route"]
                if route_id not in ROUTES:
                    return self._send(400, {"error": f"unknown route {route_id}"})
                run_key = app.start_run(receipt["task"], route_id, body,
                                        replay_of=receipt["id"])
                return self._send(202, {"run_id": run_key})
            return self._send(404, {"error": "not found"})

    return Handler


def export_markdown(r: dict) -> str:
    brief = r["brief"]
    steps = "\n".join(f"- {s}" for s in brief.get("next_steps", []))
    risks = "\n".join(f"- {s}" for s in brief.get("risks", [])) or "- none recorded"
    tools = "\n".join(f"- {t['tool']}({', '.join(t['args'])}) in {t['seconds']}s"
                      for t in r["tool_log"]) or "- no tool calls recorded"
    return f"""# Delegation receipt {r['id']}

Task: {r['task']}

Verdict: {brief.get('verdict')} | Priority: {brief.get('priority')} | Decision: {r['decision']}

{brief.get('summary', '')}

Next steps:
{steps}

Risks:
{risks}

Route: {r['route']} | Model: {r['model']} | Session: {r['session_id']} | Run: {r['run_id']}

Tools:
{tools}

Proof hash: {r['proof_hash']}
Previous hash: {r['prev_hash']}
Brief source: {brief.get('brief_source', 'not recorded')}
"""


def serve(workdir: str | Path, host: str = "127.0.0.1", port: int = 8765):
    app = App(workdir)
    server = ThreadingHTTPServer((host, port), make_handler(app))
    print(f"Delegation Ledger at http://{host}:{port}  (data in {app.workdir})")
    server.serve_forever()
