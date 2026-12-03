"""Zero-dependency HTTP Web Inspector for Cortensor OpenMinion Verifier (default port 3199)."""

from __future__ import annotations

import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from agent.cortensor_client import CortensorClient, CortensorConfig
from agent.workflow import (
    BENCHMARK_SCENARIOS,
    BUILDING_BLOCKS_SCORECARD,
    run_verification,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
UI_INDEX_PATH = Path(__file__).resolve().parent / "index.html"
DEFAULT_TRACE_PATH = REPO_ROOT / "runs" / "sample_trace.json"


class InspectorState:
    """In-memory + on-disk trace store for the Web Inspector."""

    def __init__(self, trace_path: Path = DEFAULT_TRACE_PATH) -> None:
        self.trace_path = trace_path
        self.traces: List[Dict[str, Any]] = []
        self._load_initial_trace()

    def _load_initial_trace(self) -> None:
        if self.trace_path.exists():
            try:
                loaded = json.loads(self.trace_path.read_text(encoding="utf-8"))
                self.traces.append(loaded)
                return
            except Exception:
                pass
        trace = run_verification(
            scenario_id="cortensor_poi_grounding",
            mode="offline",
            save_trace_path=self.trace_path,
        )
        self.traces.append(trace)

    @property
    def latest(self) -> Dict[str, Any]:
        return self.traces[-1]

    def execute_run(
        self,
        *,
        scenario_id: str = "cortensor_poi_grounding",
        custom_prompt: Optional[str] = None,
        node_count: int = 5,
        mode: str = "auto",
        approve_handoff: bool = True,
    ) -> Dict[str, Any]:
        trace = run_verification(
            scenario_id=scenario_id,
            custom_prompt=custom_prompt,
            node_count=node_count,
            mode=mode,
            approve_handoff=approve_handoff,
        )
        self.traces.append(trace)
        if len(self.traces) > 25:
            self.traces = self.traces[-25:]
        return trace


def make_handler(state: InspectorState):
    class InspectorHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            del format, args  # keep test & server stdout clean

        def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
            raw = json.dumps(payload, ensure_ascii=True).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _send_html(self, html_bytes: bytes, status: int = HTTPStatus.OK) -> None:
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html_bytes)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(html_bytes)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = parsed.path

            if path in ("/", "/index.html"):
                if not UI_INDEX_PATH.exists():
                    self._send_json({"error": "ui/index.html missing"}, HTTPStatus.NOT_FOUND)
                    return
                self._send_html(UI_INDEX_PATH.read_bytes())
                return

            if path == "/api/health":
                cfg = CortensorConfig.from_env()
                hc = CortensorClient(cfg).healthcheck(probe_network=False)
                self._send_json(
                    {
                        "ok": True,
                        "service": "cortensor-openminion-verifier-ui",
                        "traces_loaded": len(state.traces),
                        "cortensor": hc,
                    }
                )
                return

            if path == "/api/scenarios":
                self._send_json(
                    {"scenarios": [sc.as_dict() for sc in BENCHMARK_SCENARIOS.values()]}
                )
                return

            if path == "/api/trace/latest":
                self._send_json(state.latest)
                return

            if path == "/api/traces":
                summaries = [
                    {
                        "trace_id": t["trace_id"],
                        "created_at": t["created_at"],
                        "scenario_id": t["scenario"]["scenario_id"],
                        "title": t["scenario"]["title"],
                        "verdict": t["consensus_report"]["consensus_verdict"],
                        "agreement_pct": t["consensus_report"]["consensus_agreement_pct"],
                        "rubric_score": t["consensus_report"]["overall_rubric_score"],
                        "poi_passed": t["consensus_report"]["poi_passed"],
                    }
                    for t in reversed(state.traces)
                ]
                self._send_json({"traces": summaries})
                return

            if path == "/api/building-blocks":
                self._send_json({"building_blocks": BUILDING_BLOCKS_SCORECARD})
                return

            self._send_json({"error": f"Unknown route: {path}"}, HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path != "/api/run":
                self._send_json({"error": f"Unknown POST route: {parsed.path}"}, HTTPStatus.NOT_FOUND)
                return

            length = int(self.headers.get("Content-Length", "0") or "0")
            body_raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                body = json.loads(body_raw.decode("utf-8"))
            except json.JSONDecodeError:
                self._send_json({"error": "Invalid JSON body"}, HTTPStatus.BAD_REQUEST)
                return

            scenario_id = str(body.get("scenario_id") or "cortensor_poi_grounding")
            custom_prompt = body.get("prompt")
            node_count = max(3, min(7, int(body.get("nodes") or 5)))
            mode = str(body.get("mode") or "auto")
            approve_handoff = bool(body.get("approve_handoff", True))

            trace = state.execute_run(
                scenario_id=scenario_id,
                custom_prompt=custom_prompt,
                node_count=node_count,
                mode=mode,
                approve_handoff=approve_handoff,
            )
            self._send_json(trace, HTTPStatus.OK)

    return InspectorHandler


def create_server(
    host: str = "127.0.0.1",
    port: int = 3199,
    trace_path: Path = DEFAULT_TRACE_PATH,
) -> ThreadingHTTPServer:
    state = InspectorState(trace_path=trace_path)
    return ThreadingHTTPServer((host, port), make_handler(state))


def main() -> int:
    parser = argparse.ArgumentParser(description="Cortensor OpenMinion Verifier Web Inspector")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "3199")))
    parser.add_argument("--trace", default=str(DEFAULT_TRACE_PATH))
    args = parser.parse_args()

    server = create_server(host=args.host, port=args.port, trace_path=Path(args.trace))
    print(f"Cortensor OpenMinion Verifier UI listening on http://{args.host}:{args.port}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
