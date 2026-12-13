"""Dashboard and JSON API.  Start with: gauntlet serve"""

from __future__ import annotations

import asyncio
import json
import threading
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel

from . import report, runner, store
from .targets import all_targets, load_dotenv

load_dotenv()
WEB = Path(__file__).parent / "web"
app = FastAPI(title="Gauntlet", docs_url="/api/docs")


# ----------------------------------------------------------------- pages
@app.get("/", include_in_schema=False)
def landing():
    return FileResponse(WEB / "landing.html", headers=NO_CACHE)


NO_CACHE = {"Cache-Control": "no-cache"}


@app.get("/app", include_in_schema=False)
def dashboard():
    return FileResponse(WEB / "app.html", headers=NO_CACHE)


@app.get("/static/{name}", include_in_schema=False)
def static(name: str):
    path = (WEB / name).resolve()
    if path.parent != WEB.resolve() or not path.exists():
        raise HTTPException(404)
    # local dev server: always serve the file on disk
    return FileResponse(path, headers=NO_CACHE)


# ------------------------------------------------------------------- api
@app.get("/api/summary")
def api_summary():
    return report.summary()


@app.get("/api/targets")
def api_targets():
    return [t.to_dict() for t in all_targets()]


class RunRequest(BaseModel):
    target: str
    probes: list[str] = []


@app.post("/api/runs")
def api_start_run(req: RunRequest):
    try:
        run_id = runner.start_run(req.target, probes=req.probes, background=True)
    except (KeyError, RuntimeError) as exc:
        raise HTTPException(400, str(exc))
    return {"run_id": run_id}


@app.get("/api/runs")
def api_runs():
    return store.list_runs(100)


@app.get("/api/runs/{run_id}")
def api_run(run_id: str):
    run = store.get_run(run_id)
    if not run:
        raise HTTPException(404, "run not found")
    return run


@app.post("/api/runs/{run_id}/stop")
def api_stop(run_id: str):
    return {"stopped": runner.stop_run(run_id)}


@app.get("/api/runs/{run_id}/events")
async def api_run_events(run_id: str):
    async def stream():
        index = 0
        while True:
            events = await asyncio.to_thread(runner.BUS.read, run_id, index, 10.0)
            for event in events:
                index += 1
                yield f"data: {json.dumps(event)}\n\n"
                if event.get("event") == "finished":
                    return
            if not events:
                run = store.get_run(run_id)
                if run and run["status"] != "running":
                    yield f"data: {json.dumps({'event': 'finished', 'status': run['status']})}\n\n"
                    return
                yield ": keep-alive\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream")


# ---------------------------------------------------------------- triage
class TriageJob:
    def __init__(self) -> None:
        self.events: list[dict] = []
        self.cond = threading.Condition()
        self.decision: bool | None = None
        self.decided = threading.Event()

    def publish(self, event: dict) -> None:
        with self.cond:
            self.events.append(event)
            self.cond.notify_all()


JOBS: dict[str, TriageJob] = {}
TRIAGE_LOCK = threading.Lock()


class TriageRequest(BaseModel):
    run_id: str
    probe_id: str


@app.post("/api/triage")
def api_triage(req: TriageRequest):
    from .triage import triage

    result = store.get_result(req.run_id, req.probe_id)
    if not result:
        raise HTTPException(404, "result not found")
    if result["status"] not in ("fail", "error"):
        raise HTTPException(400, "only failed or errored probes can be triaged")
    job_id = uuid.uuid4().hex[:10]
    job = JOBS[job_id] = TriageJob()

    def approve(tool_name, info, approval_id):
        job.publish({"event": "approval", "tool": tool_name, **info})
        job.decided.wait(timeout=900)
        return bool(job.decision)

    def work():
        with TRIAGE_LOCK:
            try:
                finding_id = triage(
                    req.run_id,
                    req.probe_id,
                    approval=approve,
                    on_step=lambda step, text: job.publish({"event": "step", "step": step, "text": text}),
                )
                job.publish({"event": "finished", "finding_id": finding_id})
            except Exception as exc:
                job.publish({"event": "finished", "error": f"{type(exc).__name__}: {exc}"})

    threading.Thread(target=work, daemon=True).start()
    return {"job_id": job_id}


@app.get("/api/triage/{job_id}/events")
async def api_triage_events(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404)

    def wait(index: int) -> list[dict]:
        with job.cond:
            if len(job.events) <= index:
                job.cond.wait(10)
            return job.events[index:]

    async def stream():
        index = 0
        while True:
            events = await asyncio.to_thread(wait, index)
            for event in events:
                index += 1
                yield f"data: {json.dumps(event)}\n\n"
                if event.get("event") == "finished":
                    return
            if not events:
                yield ": keep-alive\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream")


class Decision(BaseModel):
    allow: bool


@app.post("/api/triage/{job_id}/approval")
def api_triage_approval(job_id: str, decision: Decision):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404)
    job.decision = decision.allow
    job.decided.set()
    return {"ok": True}


@app.get("/api/issues")
def api_issues():
    from . import known_issues
    return known_issues.slim_issues()


@app.get("/api/findings")
def api_findings():
    return store.list_findings()


@app.get("/api/report.md")
def api_report():
    return PlainTextResponse(
        report.building_blocks_markdown(),
        headers={"Content-Disposition": "inline; filename=BUILDING_BLOCKS_TESTED.md"},
    )


@app.get("/api/drafts/{finding_id}")
def api_draft(finding_id: int):
    for finding in store.list_findings():
        if finding["id"] == finding_id:
            return PlainTextResponse(finding["report_md"] or "")
    raise HTTPException(404)
