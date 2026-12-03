"""FastAPI backend serving CortensorSentinel live telemetry, SDK probe results, and web dashboard."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .store import SentinelStore

ROOT_DIR = Path(__file__).resolve().parents[2]
ARTIFACTS_DIR = ROOT_DIR / "artifacts"
WEB_DIR = ROOT_DIR / "web"


def create_app(db_path: str | Path | None = None) -> FastAPI:
    app = FastAPI(
        title="CortensorSentinel — OpenMinion 0.1.25 Reliability Workbench",
        version="1.0.0",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    store = SentinelStore(db_path or (ARTIFACTS_DIR / "sentinel.db"))

    @app.get("/api/health")
    def get_health() -> dict[str, Any]:
        return {
            "ok": True,
            "service": "cortensor-sentinel-minion",
            "sdk": "openminion>=0.1.25",
            "upstream_pr": "https://github.com/openminion/openminion/pull/974",
        }

    @app.get("/api/latest-receipt")
    def get_latest_receipt() -> dict[str, Any]:
        receipt_file = ARTIFACTS_DIR / "latest_run_receipt.json"
        if receipt_file.exists():
            return json.loads(receipt_file.read_text(encoding="utf-8"))
        recent = store.recent_receipts(limit=1)
        return recent[0] if recent else {"status": "empty"}

    @app.get("/api/probes")
    def get_sdk_probes() -> dict[str, Any]:
        probes_file = ARTIFACTS_DIR / "openminion_probes.json"
        if probes_file.exists():
            return json.loads(probes_file.read_text(encoding="utf-8"))
        return {"probe_count": 0, "probes": []}

    @app.get("/api/verdicts")
    def get_recent_verdicts() -> dict[str, Any]:
        return {
            "probes": store.recent_probes(limit=15),
            "verdicts": store.recent_verdicts(limit=15),
        }

    if WEB_DIR.exists():
        app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")

    return app


app = create_app()
