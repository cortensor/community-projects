"""FastAPI app. The browser talks to this; SQLite proofs run in-process."""

from __future__ import annotations

import json
import os
import re
import time
from collections import deque
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from dryundo import __version__
from dryundo.catalog import repo_root
from dryundo.service import DryUndoError, Service

WEB = repo_root() / "web"
RUNS = repo_root() / "runs"


class ProjectIn(BaseModel):
    rules: list[str] = Field(default_factory=list)


class RuleIn(BaseModel):
    rule: str


class DryRunIn(BaseModel):
    fixture_id: str | None = None
    up_sql: str | None = None
    down_sql: str | None = None


class ApplyIn(BaseModel):
    migration_id: str


class DecisionIn(BaseModel):
    decision: str


_TOKEN = re.compile(r"[A-Za-z0-9_-]{4,80}")
_WINDOW_SECONDS = 60.0
_PER_CALLER = 40
_GLOBAL = 240
_MAX_CALLERS = 4096


class _Limiter:
    """Per-caller cap, with a smaller global ceiling so one process cannot be flooded."""

    def __init__(self, per_caller: int = _PER_CALLER, global_cap: int = _GLOBAL) -> None:
        self.per_caller = per_caller
        self.global_cap = global_cap
        self.global_hits: deque[float] = deque()
        self.by_caller: dict[str, deque[float]] = {}

    def allow(self, key: str, now: float | None = None) -> bool:
        moment = time.monotonic() if now is None else now
        self._trim(self.global_hits, moment)
        if len(self.global_hits) >= self.global_cap:
            return False
        bucket = self.by_caller.setdefault(key, deque())
        self._trim(bucket, moment)
        if len(bucket) >= self.per_caller:
            return False
        self.global_hits.append(moment)
        bucket.append(moment)
        self._evict(moment)
        return True

    def _trim(self, bucket: deque[float], now: float) -> None:
        while bucket and now - bucket[0] > _WINDOW_SECONDS:
            bucket.popleft()

    def _evict(self, now: float) -> None:
        if len(self.by_caller) <= _MAX_CALLERS:
            return
        stale = [key for key, bucket in self.by_caller.items() if not bucket or now - bucket[-1] > _WINDOW_SECONDS]
        for key in stale:
            self.by_caller.pop(key, None)
        while len(self.by_caller) > _MAX_CALLERS:
            self.by_caller.pop(next(iter(self.by_caller)))


def _caller_key(request: Request) -> str:
    token = request.headers.get("x-dryundo-demo", "").strip()
    if _TOKEN.fullmatch(token):
        return "token:" + token
    host = request.client.host if request.client else "unknown"
    return "ip:" + host


def build_app(service: Service | None = None) -> FastAPI:
    app = FastAPI(title="DryUndo", version=__version__)
    app.state.service = service or Service(
        Path(os.getenv("DRYUNDO_WORKSPACE", "/tmp/dryundo-workspace")),
        echo=os.getenv("DRYUNDO_ECHO_STAMP", "1") != "0",
    )
    app.state.limiter = _Limiter()

    @app.middleware("http")
    async def limit(request: Request, call_next):
        if request.url.path.startswith("/api/") and request.method != "GET":
            if not request.app.state.limiter.allow(_caller_key(request)):
                return JSONResponse({"error": "Too many requests"}, status_code=429)
        return await call_next(request)

    @app.get("/api/health")
    def health():
        return app.state.service.health()

    @app.get("/api/fixtures")
    def fixtures():
        return app.state.service.fixtures()

    @app.get("/api/benchmark")
    def benchmark():
        path = RUNS / "benchmark" / "results.json"
        if not path.is_file():
            return {"available": False}
        return {"available": True, "results": json.loads(path.read_text(encoding="utf-8"))}

    @app.get("/api/runs/live")
    def committed_live():
        path = RUNS / "live" / "receipt.json"
        if not path.is_file():
            return {"available": False}
        return {"available": True, "receipt": json.loads(path.read_text(encoding="utf-8"))}

    @app.get("/api/runs/trace")
    def committed_trace():
        path = RUNS / "e2e" / "replay-trace.json"
        if not path.is_file():
            return {"available": False}
        return {"available": True, "trace": json.loads(path.read_text(encoding="utf-8"))}

    def token(request: Request) -> str:
        return request.headers.get("x-dryundo-demo", "")

    @app.post("/api/projects")
    def create_project(body: ProjectIn, request: Request):
        return app.state.service.create_project(body.rules, demo_token=token(request))

    @app.get("/api/projects/{project_id}")
    def project(project_id: str, request: Request):
        return app.state.service.project_view(project_id, demo_token=token(request))

    @app.post("/api/projects/{project_id}/rules")
    def add_rule(project_id: str, body: RuleIn, request: Request):
        return app.state.service.add_rule(project_id, body.rule, demo_token=token(request))

    @app.post("/api/projects/{project_id}/dry-run")
    def dry(project_id: str, body: DryRunIn, request: Request):
        return app.state.service.run_dry(
            project_id,
            fixture_id=body.fixture_id,
            up_sql=body.up_sql,
            down_sql=body.down_sql,
            demo_token=token(request),
        )

    @app.post("/api/projects/{project_id}/apply")
    def apply(project_id: str, body: ApplyIn, request: Request):
        return app.state.service.request_apply(
            project_id, body.migration_id, demo_token=token(request)
        )

    @app.post("/api/approvals/{approval_id}")
    def decide(approval_id: str, body: DecisionIn, request: Request):
        return app.state.service.resolve(approval_id, body.decision, demo_token=token(request))

    @app.get("/api/projects/{project_id}/traces")
    def traces(project_id: str, request: Request):
        return app.state.service.traces(project_id, demo_token=token(request))

    @app.get("/api/projects/{project_id}/receipts")
    def receipts(project_id: str, request: Request):
        view = app.state.service.project_view(project_id, demo_token=token(request))
        return {"project_id": project_id, "receipts": view["receipts"]}

    @app.exception_handler(DryUndoError)
    async def dry_error(_request: Request, exc: DryUndoError):
        return JSONResponse({"error": str(exc)}, status_code=400)

    if WEB.is_dir():
        app.mount("/static", StaticFiles(directory=WEB), name="static")

    @app.get("/")
    def index():
        page = WEB / "index.html"
        if not page.is_file():
            return JSONResponse({"error": "UI is not built"}, status_code=500)
        return FileResponse(page)

    @app.get("/favicon.ico")
    def favicon():
        icon = WEB / "favicon.svg"
        if icon.is_file():
            return FileResponse(icon, media_type="image/svg+xml")
        return JSONResponse({}, status_code=404)

    return app


app = build_app()
