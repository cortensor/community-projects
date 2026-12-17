"""FastAPI + SSE streaming server for SentinelGate (OpenMinion 0.1)."""

from __future__ import annotations

import asyncio
import atexit
import json
import queue
import threading
import uuid
from pathlib import Path
from typing import Any

import openminion
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from pydantic import BaseModel, Field

from .engine import SentinelGateEngine
from .models import ApprovalPrompt, AuditRunResult, TraceEvent
from .scenarios import DEMO_SCENARIOS, SCENARIOS_BY_ID

STATIC_DIR = Path(__file__).parent / "static"
BENCHMARK_FILE = Path(__file__).resolve().parent.parent / "benchmark_results.json"

app = FastAPI(
    title="SentinelGate — OpenMinion 0.1 Governed Release Gatekeeper",
    version="0.1.0",
)

engine = SentinelGateEngine()
atexit.register(engine.close)


class AuditStartRequest(BaseModel):
    payload: str = Field(min_length=1)
    scenario_id: str | None = None
    session_id: str | None = None
    approval_mode: str = Field(
        default="interactive",
        pattern="^(interactive|allow_once|deny)$",
    )
    enable_handoff: bool = True


class ApprovalDecisionRequest(BaseModel):
    approval_id: str
    decision: str = Field(pattern="^(allow_once|deny)$")


class FollowUpRequest(BaseModel):
    question: str = Field(min_length=1)


class _RunState:
    def __init__(self, run_id: str) -> None:
        self.run_id = run_id
        self.events: list[dict[str, Any]] = []
        self.event_queue: queue.Queue[dict[str, Any] | None] = queue.Queue()
        self.result: AuditRunResult | None = None
        self.error: str | None = None
        self.pending_approval: ApprovalPrompt | None = None
        self._approval_event = threading.Event()
        self._approval_decision: str = "deny"

    def push(self, kind: str, data: dict[str, Any]) -> None:
        msg = {"kind": kind, "data": data}
        self.events.append(msg)
        self.event_queue.put(msg)

    def wait_for_approval(self, prompt: ApprovalPrompt, timeout: float = 120.0) -> str:
        self.pending_approval = prompt
        self._approval_event.clear()
        self.push("approval_required", prompt.model_dump())
        signaled = self._approval_event.wait(timeout=timeout)
        self.pending_approval = None
        return self._approval_decision if signaled else "deny"

    def resolve_approval(self, approval_id: str, decision: str) -> bool:
        if not self.pending_approval or self.pending_approval.approval_id != approval_id:
            return False
        self._approval_decision = decision
        self._approval_event.set()
        return True

    def finish(self) -> None:
        self.event_queue.put(None)


_RUNS: dict[str, _RunState] = {}
_RUNS_LOCK = threading.Lock()


@app.get("/", response_class=HTMLResponse)
def index() -> Any:
    html_path = STATIC_DIR / "index.html"
    if not html_path.exists():
        return HTMLResponse("<h1>SentinelGate UI not found</h1>", status_code=404)
    return FileResponse(html_path)


@app.get("/api/health")
def health() -> dict[str, Any]:
    provider, model = engine._detect_provider_info()
    return {
        "status": "ok",
        "openminion_version": openminion.__version__,
        "provider": provider,
        "model": model,
        "config_path": engine.config_path,
        "benchmark_available": BENCHMARK_FILE.exists(),
    }


@app.get("/api/scenarios")
def list_scenarios() -> dict[str, Any]:
    return {"scenarios": DEMO_SCENARIOS}


@app.get("/api/benchmarks/latest")
def latest_benchmark() -> dict[str, Any]:
    if not BENCHMARK_FILE.exists():
        return {"available": False, "data": None}
    return {
        "available": True,
        "data": json.loads(BENCHMARK_FILE.read_text(encoding="utf-8")),
    }


@app.post("/api/audits")
def start_audit(req: AuditStartRequest) -> dict[str, Any]:
    run_id = f"run-{uuid.uuid4().hex[:8]}"
    state = _RunState(run_id)
    with _RUNS_LOCK:
        _RUNS[run_id] = state

    def _worker() -> None:
        def _on_event(ev: TraceEvent) -> None:
            state.push("trace", ev.model_dump())

        waiter = state.wait_for_approval if req.approval_mode == "interactive" else None
        try:
            res = engine.run_audit(
                req.payload,
                session_id=req.session_id,
                scenario_id=req.scenario_id,
                approval_policy=req.approval_mode
                if req.approval_mode in {"allow_once", "deny"}
                else "allow_once",
                approval_waiter=waiter,
                on_event=_on_event,
                enable_handoff=req.enable_handoff,
            )
            state.result = res
            state.push("result", res.model_dump())
        except Exception as exc:
            state.error = str(exc)
            state.push("error", {"message": str(exc)})
        finally:
            state.finish()

    threading.Thread(target=_worker, daemon=True).start()
    return {"run_id": run_id, "status": "started"}


@app.get("/api/audits/{run_id}/stream")
async def stream_audit(run_id: str) -> StreamingResponse:
    with _RUNS_LOCK:
        state = _RUNS.get(run_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Audit run not found")

    async def _gen():
        loop = asyncio.get_running_loop()
        while True:
            item = await loop.run_in_executor(None, state.event_queue.get)
            if item is None:
                yield "event: done\ndata: {}\n\n"
                break
            yield f"event: {item['kind']}\ndata: {json.dumps(item['data'])}\n\n"

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/audits/{run_id}")
def get_audit(run_id: str) -> dict[str, Any]:
    with _RUNS_LOCK:
        state = _RUNS.get(run_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Audit run not found")
    return {
        "run_id": run_id,
        "done": state.result is not None or state.error is not None,
        "error": state.error,
        "pending_approval": (
            state.pending_approval.model_dump() if state.pending_approval else None
        ),
        "result": state.result.model_dump() if state.result else None,
    }


@app.post("/api/audits/{run_id}/approve")
def approve_audit(run_id: str, req: ApprovalDecisionRequest) -> dict[str, Any]:
    with _RUNS_LOCK:
        state = _RUNS.get(run_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Audit run not found")
    ok = state.resolve_approval(req.approval_id, req.decision)
    if not ok:
        raise HTTPException(
            status_code=409,
            detail="No matching pending approval for this approval_id",
        )
    return {"resolved": True, "approval_id": req.approval_id, "decision": req.decision}


@app.post("/api/sessions/{session_id}/followup")
def session_followup(session_id: str, req: FollowUpRequest) -> dict[str, Any]:
    return engine.follow_up_session(session_id, req.question)


@app.get("/api/scenarios/{scenario_id}")
def get_scenario(scenario_id: str) -> dict[str, Any]:
    sc = SCENARIOS_BY_ID.get(scenario_id)
    if not sc:
        raise HTTPException(status_code=404, detail="Scenario not found")
    return dict(sc)
