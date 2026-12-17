"""FastAPI application assembly: REST routes, WebSocket hub, proxy and static SPA hosting."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

import httpx
import openminion
from fastapi import APIRouter, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

import minion_xray
from minion_xray.analyzer.demo_traces import load_demo_traces
from minion_xray.models import (
    PROVIDER_PRESETS,
    ApprovalDecisionRequest,
    CreateRunRequest,
    DiagnoseRequest,
    HealthResponse,
    ProviderSettings,
    SettingsResponse,
    TraceRunDetail,
    TraceRunSummary,
    WorkbenchTurnRequest,
    WorkbenchTurnResponse,
)
from minion_xray.proxy import ProxyRouteRegistry
from minion_xray.proxy.routes import create_proxy_router
from minion_xray.runtime.approval_hub import ApprovalHub
from minion_xray.runtime.config_bridge import ManagedConfigBridge, SettingsStore
from minion_xray.runtime.doctor import DoctorWorkflow
from minion_xray.runtime.workbench import WorkbenchRunner
from minion_xray.server.ws_hub import WSHub
from minion_xray.storage.db import TraceStore

logger = logging.getLogger(__name__)
_RESERVED_SPA_PREFIXES = frozenset({"api", "proxy", "ws"})
_DEFAULT_STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@dataclass(slots=True)
class AppServices:
    """Container for all long-lived services attached to ``app.state.services``."""

    store: TraceStore
    settings_store: SettingsStore
    config_bridge: ManagedConfigBridge
    registry: ProxyRouteRegistry
    hub: WSHub
    approval_hub: ApprovalHub
    workbench: WorkbenchRunner
    doctor: DoctorWorkflow
    http_client: httpx.AsyncClient
    proxy_port: int
    static_dir: Path


def _resolve_dirs(
    data_dir: str | Path | None, db_path: str | Path | None, workspace_dir: str | Path | None
) -> tuple[Path, Path, Path]:
    if data_dir is not None:
        data_path = Path(data_dir).expanduser()
    elif db_path is not None:
        data_path = Path(db_path).expanduser().parent
    else:
        data_path = Path.cwd() / "data"
    data_path = data_path.resolve()
    data_path.mkdir(parents=True, exist_ok=True)
    db_file = (
        Path(db_path).expanduser().resolve()
        if db_path is not None
        else data_path / "minion_xray.db"
    )
    db_file.parent.mkdir(parents=True, exist_ok=True)
    if workspace_dir is not None:
        workspace_path = Path(workspace_dir).expanduser().resolve()
    else:
        workspace_path = data_path / "workspace"
    workspace_path.mkdir(parents=True, exist_ok=True)
    return data_path, db_file, workspace_path


def _build_services(
    *,
    data_dir: str | Path | None,
    db_path: str | Path | None,
    workspace_dir: str | Path | None,
    proxy_port: int,
    provider_override: str | None,
    static_dir: str | Path | None,
) -> AppServices:
    data_path, db_file, workspace_path = _resolve_dirs(data_dir, db_path, workspace_dir)
    store = TraceStore(db_file)
    settings_store = SettingsStore(data_path, default_workspace=workspace_path)
    config_bridge = ManagedConfigBridge(data_path, proxy_port)
    registry = ProxyRouteRegistry.from_presets()
    for preset_id, upstream_url in settings_store.get_all_upstreams().items():
        registry.register(preset_id, upstream_url)
    hub = WSHub()
    approval_hub = ApprovalHub(emit_event=hub.publish_sync)
    workbench = WorkbenchRunner(
        store=store,
        settings_store=settings_store,
        config_bridge=config_bridge,
        approval_hub=approval_hub,
        emit_event=hub.publish_sync,
        provider_override=provider_override,
    )
    doctor = DoctorWorkflow(
        store=store,
        settings_store=settings_store,
        config_bridge=config_bridge,
        approval_hub=approval_hub,
        emit_event=hub.publish_sync,
        provider_override=provider_override,
    )
    static_path = Path(static_dir).expanduser().resolve() if static_dir else _DEFAULT_STATIC_DIR
    return AppServices(
        store=store,
        settings_store=settings_store,
        config_bridge=config_bridge,
        registry=registry,
        hub=hub,
        approval_hub=approval_hub,
        workbench=workbench,
        doctor=doctor,
        http_client=httpx.AsyncClient(
            timeout=httpx.Timeout(connect=30.0, read=None, write=60.0, pool=30.0)
        ),
        proxy_port=proxy_port,
        static_dir=static_path,
    )


def _register_meta_routes(router: APIRouter, services: AppServices) -> None:
    @router.get("/api/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(
            version=minion_xray.__version__,
            openminion_version=getattr(openminion, "__version__", "unknown"),
            proxy_port=services.proxy_port,
        )

    @router.get("/api/settings", response_model=SettingsResponse)
    def get_settings() -> SettingsResponse:
        return SettingsResponse(
            settings=services.settings_store.get_view(),
            presets=list(PROVIDER_PRESETS.values()),
            preset_profiles=services.settings_store.get_preset_profiles(),
        )

    @router.put("/api/settings", response_model=SettingsResponse)
    def put_settings(payload: ProviderSettings) -> SettingsResponse:
        view = services.settings_store.save_settings(payload)
        for preset_id, upstream_url in services.settings_store.get_all_upstreams().items():
            services.registry.register(preset_id, upstream_url)
        return SettingsResponse(
            settings=view,
            presets=list(PROVIDER_PRESETS.values()),
            preset_profiles=services.settings_store.get_preset_profiles(),
        )

    @router.get("/api/openminion/diagnostics")
    async def diagnostics() -> dict[str, object]:
        report = await asyncio.to_thread(services.workbench.get_runtime_diagnostics)
        return {
            "runtime_posture": report.get("runtime_posture", {}),
            "tool_inventory_report": report.get("tool_inventory_report", {}),
        }


def _register_run_routes(router: APIRouter, services: AppServices) -> None:
    @router.get("/api/runs", response_model=list[TraceRunSummary])
    def list_runs() -> list[TraceRunSummary]:
        return services.store.list_runs()

    @router.post("/api/runs", response_model=TraceRunSummary)
    def create_run(payload: CreateRunRequest | None = None) -> TraceRunSummary:
        request = payload or CreateRunRequest()
        return services.store.create_run(request.title, session_id=request.session_id)

    @router.get("/api/runs/{run_id}", response_model=TraceRunDetail)
    def get_run(run_id: str) -> TraceRunDetail:
        detail = services.store.get_run_detail(run_id)
        if detail is None:
            raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
        return detail

    @router.delete("/api/runs/{run_id}")
    def delete_run(run_id: str) -> dict[str, object]:
        if not services.store.delete_run(run_id):
            raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
        return {"deleted": True, "run_id": run_id}

    @router.post("/api/demo/load", response_model=list[TraceRunSummary])
    def load_demo() -> list[TraceRunSummary]:
        return load_demo_traces(services.store)


def _register_workbench_routes(router: APIRouter, services: AppServices) -> None:
    @router.post("/api/workbench/turn", response_model=WorkbenchTurnResponse)
    def start_turn(payload: WorkbenchTurnRequest) -> WorkbenchTurnResponse:
        return services.workbench.start_turn(payload)

    @router.post("/api/workbench/approvals/{approval_id}")
    def resolve_approval(approval_id: str, payload: ApprovalDecisionRequest) -> dict[str, object]:
        if not services.approval_hub.resolve(approval_id, payload.decision):
            raise HTTPException(status_code=404, detail=f"Approval not found: {approval_id}")
        return {"approval_id": approval_id, "decision": payload.decision}

    @router.post("/api/workbench/cancel/{turn_id}")
    def cancel_turn(turn_id: str) -> dict[str, object]:
        if not services.workbench.cancel_turn(turn_id):
            raise HTTPException(status_code=404, detail=f"Turn not found: {turn_id}")
        return {"cancelled": True, "turn_id": turn_id}

    @router.post("/api/diagnose/{run_id}", status_code=202)
    def diagnose(run_id: str, payload: DiagnoseRequest | None = None) -> dict[str, object]:
        request = payload or DiagnoseRequest()
        if not services.store.run_exists(run_id):
            raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
        services.doctor.start_diagnosis_async(run_id, export_patch=request.export_patch)
        return {"run_id": run_id, "status": "running", "export_patch": request.export_patch}


def _register_ws_route(router: APIRouter, services: AppServices) -> None:
    @router.websocket("/ws/events")
    async def ws_events(ws: WebSocket) -> None:
        await services.hub.connect(ws)
        try:
            while True:
                await ws.receive_text()
        except WebSocketDisconnect:
            logger.debug("WebSocket client disconnected")
        except Exception as exc:  # noqa: BLE001 - log unexpected socket errors, always cleanup
            logger.debug("WebSocket session ended with error: %s", exc)
        finally:
            services.hub.disconnect(ws)


def _build_api_router(services: AppServices) -> APIRouter:
    router = APIRouter()
    _register_meta_routes(router, services)
    _register_run_routes(router, services)
    _register_workbench_routes(router, services)
    _register_ws_route(router, services)
    return router


def _spa_response(static_dir: Path, full_path: str) -> Response:
    if full_path.split("/", 1)[0] in _RESERVED_SPA_PREFIXES:
        raise HTTPException(status_code=404, detail="Not Found")
    if full_path:
        root = static_dir.resolve()
        candidate = (root / full_path).resolve()
        if candidate.is_relative_to(root) and candidate.is_file():
            return FileResponse(candidate)
    index_file = static_dir / "index.html"
    if not index_file.is_file():
        return JSONResponse(
            status_code=503,
            content={"detail": "Frontend build not found. Run 'npm run build' in frontend/."},
        )
    return FileResponse(index_file, media_type="text/html")


def _mount_static(app: FastAPI, static_dir: Path) -> None:
    assets_dir = static_dir / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.api_route("/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def spa_fallback(full_path: str) -> Response:
        return _spa_response(static_dir, full_path)


def _make_lifespan(
    services: AppServices, preload_demo: bool
) -> Callable[[FastAPI], AbstractAsyncContextManager[None]]:
    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        services.hub.bind_loop(asyncio.get_running_loop())
        if preload_demo:
            load_demo_traces(services.store)
        try:
            yield
        finally:
            try:
                await asyncio.to_thread(services.workbench.shutdown)
                await asyncio.to_thread(services.doctor.shutdown)
                services.approval_hub.cancel_all()
                await services.http_client.aclose()
            finally:
                services.hub.bind_loop(None)
                services.store.close()

    return lifespan


def create_app(
    *,
    data_dir: str | Path | None = None,
    db_path: str | Path | None = None,
    workspace_dir: str | Path | None = None,
    proxy_port: int = 8787,
    preload_demo: bool = False,
    provider_override: str | None = None,
    static_dir: str | Path | None = None,
) -> FastAPI:
    """Assemble the Minion X-Ray FastAPI application and its service container."""
    services = _build_services(
        data_dir=data_dir,
        db_path=db_path,
        workspace_dir=workspace_dir,
        proxy_port=proxy_port,
        provider_override=provider_override,
        static_dir=static_dir,
    )
    app = FastAPI(
        title="Minion X-Ray",
        version=minion_xray.__version__,
        lifespan=_make_lifespan(services, preload_demo),
    )
    app.state.services = services
    app.include_router(_build_api_router(services))
    app.include_router(
        create_proxy_router(
            services.store,
            services.registry,
            emit_event=services.hub.publish_sync,
            http_client=services.http_client,
        )
    )
    _mount_static(app, services.static_dir)
    return app


__all__ = ["AppServices", "create_app"]
