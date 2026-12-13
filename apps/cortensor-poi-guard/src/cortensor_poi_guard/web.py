"""FastAPI Web Dashboard & REST API for Cortensor Proof-of-Inference Guard."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from . import __version__
from .agent import PoiGuardService
from .config import PoiGuardConfig
from .mock_router import list_scenarios

STATIC_DIR = Path(__file__).resolve().parent / "static"

SDK_FINDINGS: list[dict[str, str]] = [
    {
        "id": "OM-01",
        "severity": "high",
        "area": "Transport / CortensorProvider (Windows)",
        "title": "ProviderHTTPClient routes loopback 127.0.0.1 through Windows system proxy -> HTTP 502",
        "location": "openminion/modules/llm/providers/transport/client.py:86",
        "summary": (
            "httpx.Client(follow_redirects=True, trust_env=True) reads Windows registry proxies "
            "without applying ProxyOverride for 127.0.0.1/localhost. CortensorProvider's default "
            "local router URL (http://127.0.0.1:8080/api/v2/completions) fails with HTTP 502 unless "
            "NO_PROXY=127.0.0.1,localhost is explicitly set."
        ),
        "workaround": "Automatically inject 127.0.0.1,localhost,::1 into NO_PROXY before APIRuntime startup.",
    },
    {
        "id": "OM-02",
        "severity": "high",
        "area": "Agent Output Validation & Permissions",
        "title": "approval_callback returning False breaks typed Agent(output_type=BaseModel)",
        "location": "openminion/api/agent.py:409",
        "summary": (
            "Denying a dangerous=True tool via approval_callback short-circuits the turn with plain prose "
            "'<agent>: Confirmation denied. The action was not run.' and passes it into _coerce_output(), "
            "raising AgentOutputValidationError instead of feeding a policy-denied tool observation back to the LLM."
        ),
        "workaround": "Catch AgentOutputValidationError for confirmation-denied turns and emit a structured policy verdict.",
    },
    {
        "id": "OM-03",
        "severity": "medium",
        "area": "Runtime Lifecycle (Windows SQLite)",
        "title": "APIRuntime.close() leaves brain/sessions.db handle open on Windows (WinError 32)",
        "location": "openminion/api/runtime.py:171",
        "summary": (
            "After runtime.close(), .openminion/state/brain/sessions.db remains locked by an unclosed SQLite "
            "connection in BrainBridgeService, breaking TemporaryDirectory cleanup in Windows pytest suites."
        ),
        "workaround": "Use ignore_cleanup_errors=True on Windows temp dirs and recommend closing brain storage connections in close().",
    },
    {
        "id": "OM-04",
        "severity": "medium",
        "area": "BrainRunner Tool Message Truncation",
        "title": "TOOL_MESSAGE_STRING_LIMIT = 1200 silently truncates structured JSON tool outputs",
        "location": "openminion/modules/brain/constants.py:81",
        "summary": (
            "Tool return strings longer than 1200 chars are hard-sliced mid-JSON before being sent to the LLM, "
            "causing downstream JSON parsing or reasoning errors on telemetry-rich tools."
        ),
        "workaround": "Return compact summary JSON (<900 chars) to the LLM while keeping full artifacts in run context.",
    },
    {
        "id": "OM-05",
        "severity": "low",
        "area": "Handoff & Subagent Policy Scope",
        "title": "Handoff tools default to WRITE_SAFE even for read-only bounded subagents",
        "location": "openminion/api/handoff.py:235",
        "summary": (
            "build_delegate_family_spec hardcodes min_scope_default='WRITE_SAFE', prompting confirmation on "
            "read-only subagent delegations unless overridden."
        ),
        "workaround": "Auto-approve transfer_to_forensic_auditor inside approval_callback while preserving strict gating on dangerous tools.",
    },
    {
        "id": "OM-06",
        "severity": "low",
        "area": "SDK Ergonomics & Bootstrap Overhead",
        "title": "APIRuntime loads all 106 built-in tools & runs 4+ LLM passes for narrow SDK agents",
        "location": "openminion/api/core/bootstrap.py",
        "summary": (
            "Even an embedded Agent restricted to 4 custom @tool functions registers all 106 built-in tools, "
            "runs 10 SQLite migrations, and triggers internal freshness-routing / closure classifiers. Also "
            "CortensorProvider is not re-exported from openminion.modules.llm.providers.cortensor."
        ),
        "workaround": "Expose a lightweight embedded profile flag in APIRuntime.from_config() and re-export CortensorProvider.",
    },
    {
        "id": "OM-07",
        "severity": "low",
        "area": "Context Service Logging",
        "title": "Repeated 'context selection credit failed: record not found' warnings on fresh sessions",
        "location": "openminion/modules/context/service.py",
        "summary": (
            "Fresh ephemeral turns log multiple WARNING entries when attempting to credit non-existent context selection IDs."
        ),
        "workaround": "Downgrade missing ephemeral credit IDs to DEBUG or check existence prior to update.",
    },
]


class VerifyRequest(BaseModel):
    scenario: str = Field(default="healthy_quorum")
    prompt: str | None = Field(default=None)
    release_id: str | None = Field(default=None)
    session_ids: list[int] | None = Field(default=None)
    quorum_threshold: float = Field(default=0.75, ge=0.1, le=1.0)
    approve_promotion: bool = Field(default=True)
    openminion_session_id: str | None = Field(default=None)
    resume_session: bool = Field(default=False)


class FollowupRequest(BaseModel):
    session_id: str
    question: str = Field(
        default="Summarize last release audit verdict in this resumed OpenMinion session."
    )


def create_app(
    *,
    config: PoiGuardConfig | None = None,
    service: PoiGuardService | None = None,
    seed_demo_run: bool = False,
) -> FastAPI:
    """Create the FastAPI application wired to a live PoiGuardService."""
    owns_service = service is None
    svc = service or PoiGuardService(config=config)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        svc.start()
        if seed_demo_run and not svc.list_runs():
            svc.run_verification(scenario="healthy_quorum", approve_promotion=True)
        try:
            yield
        finally:
            if owns_service:
                svc.close()

    app = FastAPI(
        title="Cortensor Proof-of-Inference Guard",
        version=__version__,
        description=(
            "Multi-node Cortensor Proof-of-Inference verification & release-guard "
            "agent powered by OpenMinion 0.1.26 Python SDK."
        ),
        lifespan=lifespan,
    )
    app.state.poi_service = svc

    @app.get("/", response_class=HTMLResponse)
    def dashboard_home() -> HTMLResponse:
        html_path = STATIC_DIR / "index.html"
        if not html_path.exists():
            return HTMLResponse("<h1>Cortensor PoI Guard</h1><p>Dashboard asset missing.</p>")
        return HTMLResponse(html_path.read_text(encoding="utf-8"))

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        diag = svc.get_diagnostics()
        return {
            "ok": True,
            "app": "cortensor-poi-guard",
            "version": __version__,
            "openminion_version": diag["openminion_version"],
            "mode": diag["mode"],
            "provider": diag["provider"],
            "model": diag["model"],
            "runtime_mode": diag["runtime_mode"],
            "runs_completed": len(svc.list_runs()),
        }

    @app.get("/api/scenarios")
    def get_scenarios() -> list[dict[str, Any]]:
        return [s.model_dump(mode="json") for s in list_scenarios()]

    @app.post("/api/verify")
    def run_verify(req: VerifyRequest) -> dict[str, Any]:
        record = svc.run_verification(
            prompt=req.prompt,
            release_id=req.release_id,
            scenario=req.scenario,
            session_ids=req.session_ids,
            quorum_threshold=req.quorum_threshold,
            approve_promotion=req.approve_promotion,
            openminion_session_id=req.openminion_session_id,
            resume_session=req.resume_session,
        )
        return record.model_dump(mode="json")

    @app.post("/api/followup")
    def run_followup(req: FollowupRequest) -> dict[str, Any]:
        return svc.run_followup_turn(
            session_id=req.session_id,
            question=req.question,
        )

    @app.get("/api/runs")
    def get_runs() -> list[dict[str, Any]]:
        return [r.model_dump(mode="json") for r in svc.list_runs()]

    @app.get("/api/runs/{run_uuid}")
    def get_run(run_uuid: str) -> dict[str, Any]:
        found = svc.get_run(run_uuid)
        if found is None:
            raise HTTPException(status_code=404, detail=f"Run not found: {run_uuid}")
        return found.model_dump(mode="json")

    @app.get("/api/diagnostics")
    def get_diagnostics() -> dict[str, Any]:
        return svc.get_diagnostics()

    @app.get("/api/memory")
    def get_memory() -> dict[str, Any]:
        return svc.export_memory_bundle()

    @app.get("/api/sdk-findings")
    def get_sdk_findings() -> list[dict[str, str]]:
        return SDK_FINDINGS

    return app
