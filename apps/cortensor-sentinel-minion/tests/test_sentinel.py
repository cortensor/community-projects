"""Deterministic unit & SDK integration tests for CortensorSentinel."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
import httpx

from cortensor_sentinel.sentinel_agent import stable_session_id
from cortensor_sentinel.server import create_app
from cortensor_sentinel.store import SentinelStore
from cortensor_sentinel.tools import build_sentinel_tools, probe_single_endpoint
from probes.run_probes import run_all_probes


class _MockResponse:
    def __init__(self, status_code: int, payload: dict[str, object]) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self) -> dict[str, object]:
        return self._payload


def test_stable_session_id_is_deterministic() -> None:
    first = stable_session_id("cortensor-mainnet-alpha")
    second = stable_session_id("cortensor-mainnet-alpha")
    other = stable_session_id("cortensor-testnet-beta")
    assert first == second
    assert first.startswith("sentinel-")
    assert first != other


def test_probe_single_endpoint_evm_rpc_healthy_and_chain_mismatch() -> None:
    def fake_post(self: object, url: str, json: dict[str, object]) -> _MockResponse:
        del self, url
        if json["method"] == "eth_blockNumber":
            return _MockResponse(200, {"jsonrpc": "2.0", "id": 1, "result": "0x100"})
        return _MockResponse(200, {"jsonrpc": "2.0", "id": 2, "result": "0x66eee"})

    with patch.object(httpx.Client, "post", fake_post):
        ok_probe = probe_single_endpoint(
            "Arb-Sepolia",
            "https://sepolia-rollup.arbitrum.io/rpc",
            kind="evm_rpc",
            expected_chain_id=421614,
        )
        assert ok_probe.reachable is True
        assert ok_probe.chain_id_match is True
        assert ok_probe.severity == "OK"
        assert ok_probe.block_or_version == "block #256"
        assert len(ok_probe.evidence_sha256) == 64

        mismatch_probe = probe_single_endpoint(
            "Wrong-Chain",
            "https://sepolia-rollup.arbitrum.io/rpc",
            kind="evm_rpc",
            expected_chain_id=1,
        )
        assert mismatch_probe.chain_id_match is False
        assert mismatch_probe.severity == "CRITICAL"


def test_sentinel_tools_persist_probes_verdicts_and_failover(tmp_path: Path) -> None:
    store = SentinelStore(tmp_path / "sentinel.db")
    bundle = build_sentinel_tools(store, run_id="run-unit-1", artifacts_dir=tmp_path / "artifacts")

    def fake_get(self: object, url: str) -> _MockResponse:
        del self, url
        return _MockResponse(503, {"error": "router overloaded"})

    with patch.object(httpx.Client, "get", fake_get):
        raw_probe = bundle["probe_endpoint_health"](
            name="Canary-Router",
            url="http://127.0.0.1:19999/v1",
            kind="cortensor_router",
            expected_chain_id=0,
            sla_latency_ms=500.0,
        )
    parsed_probe = json.loads(raw_probe)
    assert parsed_probe["severity"] == "CRITICAL"

    raw_verdict = bundle["record_incident_verdict"](
        target_name="Canary-Router",
        severity="critical",
        summary="Router returned HTTP 503",
        recommended_action="Fail over to standby",
        evidence_sha256=parsed_probe["evidence_sha256"],
    )
    assert json.loads(raw_verdict)["severity"] == "CRITICAL"

    raw_history = bundle["query_incident_history"](limit=5)
    assert json.loads(raw_history)["count"] == 1

    raw_failover = bundle["stage_failover_plan"](
        degraded_endpoint="Canary-Router",
        backup_endpoint="Arb-Sepolia",
        reason="HTTP 503",
        evidence_sha256=parsed_probe["evidence_sha256"],
    )
    failover = json.loads(raw_failover)
    assert Path(failover["staged_path"]).exists()
    assert len(store.recent_probes()) == 1
    assert len(store.recent_verdicts()) == 1


def test_openminion_sdk_probe_suite_executes_cleanly(tmp_path: Path) -> None:
    out_file = tmp_path / "probes.json"
    summary = run_all_probes(out_file)
    assert out_file.exists()
    assert summary["probe_count"] == 6
    by_id = {p["probe_id"]: p["verdict"] for p in summary["probes"]}
    assert by_id["P01"] == "PASS"
    assert by_id["P02"] == "PASS"
    assert by_id["P03"] == "PASS"
    assert by_id["P04"] == "PASS"
    assert by_id["P05"] in {"CONFIRMED_UPSTREAM_BUG_973", "FIXED_IN_PATCHED_RUNTIME"}
    assert by_id["P06"] == "PASS"


def test_fastapi_server_endpoints(tmp_path: Path) -> None:
    client = TestClient(create_app(tmp_path / "api.db"))
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["ok"] is True
    verdicts = client.get("/api/verdicts")
    assert verdicts.status_code == 200
    assert "verdicts" in verdicts.json()
