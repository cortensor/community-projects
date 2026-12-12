"""Tests for Cortensor collectors and SQLite storage using recorded fixtures."""

from __future__ import annotations

import json
from pathlib import Path

import httpx

from night_shift.collectors import run_all_collectors
from night_shift.config import NightShiftConfig
from night_shift.storage import (
    compute_metric_baseline,
    get_latest_metrics,
    init_db,
)


FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"

URL_TO_FIXTURE = {
    "https://explorer.cortensor.network/api/v2/stats": "explorer_stats.json",
    "https://explorer.cortensor.network/api/v2/blocks": "explorer_blocks.json",
    "https://db-be-mainnet1.cortensor.network/active-nodes-count": "dashboard_active_nodes_count.json",
    "https://db-be-mainnet1.cortensor.network/active-nodes-stats": "dashboard_active_nodes_stats.json",
    "https://db-be-mainnet1.cortensor.network/all-node-version-summary": "dashboard_node_versions.json",
    "https://api.cortensor.app/health": "portal_health.json",
}


def _fixture_transport(overrides: dict[str, httpx.Response] | None = None) -> httpx.MockTransport:
    overrides = overrides or {}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url in overrides:
            return overrides[url]
        fname = URL_TO_FIXTURE.get(url)
        if not fname:
            return httpx.Response(404, json={"error": "not found"})
        envelope = json.loads((FIXTURES_DIR / fname).read_text(encoding="utf-8"))
        return httpx.Response(envelope["status_code"], json=envelope["body"])

    return httpx.MockTransport(handler)


def test_collectors_record_metrics_and_baselines(tmp_path: Path) -> None:
    db_path = tmp_path / "night_shift.db"
    init_db(db_path)
    config = NightShiftConfig.from_env(root=tmp_path)

    with httpx.Client(transport=_fixture_transport()) as client:
        results = run_all_collectors(config, db_path=db_path, client=client)

    assert len(results) == 6
    assert all(r.ok for r in results)

    latest = get_latest_metrics(db_path)
    assert latest["explorer.total_blocks"]["value"] == 3119512.0
    assert latest["explorer.latest_block_height"]["value"] == 3120053.0
    assert latest["dashboard.active_nodes_5m"]["value"] == 19.0
    assert latest["dashboard.total_nodes_registered"]["value"] == 36.0
    assert latest["portal.healthy"]["value"] == 1.0
    assert latest["portal.model.gemma4.sessions"]["value"] == 4.0

    baseline = compute_metric_baseline(db_path, "dashboard.active_nodes_5m")
    assert baseline is not None
    assert baseline["count"] == 1.0
    assert baseline["mean"] == 19.0


def test_collectors_isolate_malformed_and_http_errors(tmp_path: Path) -> None:
    db_path = tmp_path / "night_shift.db"
    init_db(db_path)
    config = NightShiftConfig.from_env(root=tmp_path)

    overrides = {
        "https://explorer.cortensor.network/api/v2/stats": httpx.Response(
            200, content=b"{bad json"
        ),
        "https://api.cortensor.app/health": httpx.Response(503, text="unavailable"),
    }
    with httpx.Client(transport=_fixture_transport(overrides)) as client:
        results = run_all_collectors(config, db_path=db_path, client=client)

    by_source = {r.source: r for r in results}
    assert by_source["explorer_stats"].ok is False
    assert "malformed_json" in (by_source["explorer_stats"].error or "")
    assert by_source["portal_health"].ok is False
    assert by_source["portal_health"].error == "http_503"
    assert by_source["dashboard_active_nodes"].ok is True


def _fixture_response(url: str) -> httpx.Response:
    envelope = json.loads((FIXTURES_DIR / URL_TO_FIXTURE[url]).read_text(encoding="utf-8"))
    return httpx.Response(envelope["status_code"], json=envelope["body"])


def test_single_read_timeout_is_retried_once(tmp_path: Path, monkeypatch) -> None:
    """Field case 2026-12-04 16:03 UTC: one 15 s ReadTimeout on /api/v2/blocks, next cycle fine."""
    monkeypatch.setattr("night_shift.collectors.TRANSIENT_RETRY_DELAY_SECONDS", 0.0)
    blocks_calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/api/v2/blocks"):
            blocks_calls["n"] += 1
            if blocks_calls["n"] == 1:
                raise httpx.ReadTimeout("The read operation timed out", request=request)
        return _fixture_response(url)

    init_db(tmp_path / "ns.db")
    config = NightShiftConfig.from_env(root=tmp_path)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        results = run_all_collectors(config, db_path=tmp_path / "ns.db", client=client)

    blocks = next(r for r in results if r.source == "explorer_blocks")
    assert blocks_calls["n"] == 2
    assert blocks.ok and blocks.error is None
    # Not silenced: the recovered first-try error travels with the result.
    assert blocks.transient_error == "network_error: ReadTimeout: The read operation timed out"
    assert all(r.ok for r in results)
    assert all(r.transient_error is None for r in results if r.source != "explorer_blocks")


def test_persistent_timeout_still_fails_after_one_retry(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("night_shift.collectors.TRANSIENT_RETRY_DELAY_SECONDS", 0.0)
    blocks_calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/api/v2/blocks"):
            blocks_calls["n"] += 1
            raise httpx.ReadTimeout("The read operation timed out", request=request)
        return _fixture_response(url)

    init_db(tmp_path / "ns.db")
    config = NightShiftConfig.from_env(root=tmp_path)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        results = run_all_collectors(config, db_path=tmp_path / "ns.db", client=client)

    blocks = next(r for r in results if r.source == "explorer_blocks")
    assert blocks_calls["n"] == 2
    assert not blocks.ok
    assert blocks.error == "network_error: ReadTimeout: The read operation timed out"
    assert blocks.transient_error == "network_error: ReadTimeout: The read operation timed out"


def test_http_error_status_is_not_retried(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("night_shift.collectors.TRANSIENT_RETRY_DELAY_SECONDS", 0.0)
    blocks_calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/api/v2/blocks"):
            blocks_calls["n"] += 1
            return httpx.Response(503)
        return _fixture_response(url)

    init_db(tmp_path / "ns.db")
    config = NightShiftConfig.from_env(root=tmp_path)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        results = run_all_collectors(config, db_path=tmp_path / "ns.db", client=client)

    blocks = next(r for r in results if r.source == "explorer_blocks")
    assert blocks_calls["n"] == 1
    assert blocks.error == "http_503"


def test_recovered_collect_is_reported_as_warning_not_dropped() -> None:
    from night_shift.observability import classify_event

    recovered = {"source": "explorer_blocks", "ok": True, "error": None,
                 "transient_error": "network_error: ReadTimeout: The read operation timed out"}
    failed = dict(recovered, ok=False, error="network_error: ReadTimeout: The read operation timed out")
    clean = {"source": "explorer_blocks", "ok": True, "error": None, "transient_error": None}
    assert classify_event("collect", recovered) == "warning"
    assert classify_event("collect", failed) == "error"
    assert classify_event("collect", clean) is None
