"""Tests for OpenMinion tools.fetch probing (#1025 guard), provider specs, and CLI helpers."""

from __future__ import annotations

from pathlib import Path

import pytest

from cronproof_minion.cli import main as cli_main
from cronproof_minion.fetch_probe import probe_endpoint_with_openminion_fetch
from cronproof_minion.fixtures import LocalFixtureServer
from cronproof_minion.proofcron_engine import ReceiptLedger, evaluate_invariants
from cronproof_minion.providers import build_provider_spec


def test_openminion_fetch_probes_healthy_and_silent_failure() -> None:
    with LocalFixtureServer() as srv:
        snap_ok = probe_endpoint_with_openminion_fetch(srv.target_for("healthy"))
        assert snap_ok.head_ok is True
        assert snap_ok.head_status == 200
        assert snap_ok.get_ok is True
        assert snap_ok.get_status == 200
        assert isinstance(snap_ok.parsed_json, dict)
        assert snap_ok.parsed_json["status"] == "ok"

        snap_silent = probe_endpoint_with_openminion_fetch(srv.target_for("silent-failure"))
        assert snap_silent.get_ok is True
        assert snap_silent.get_status == 200
        assert snap_silent.parsed_json is None
        assert snap_silent.body_preview.strip() == "OK"


def test_openminion_fetch_survives_issue_1025_duplicate_content_length() -> None:
    with LocalFixtureServer() as srv:
        target = srv.target_for("stale-duplicate-cl")
        snap = probe_endpoint_with_openminion_fetch(target)
        # OpenMinion 0.1.25 fetch.head fails on proxy-merged duplicate Content-Length (#1025),
        # but CronProof Minion captures head_error safely and still completes GET evidence!
        assert snap.head_ok is False
        assert snap.head_error is not None
        assert "invalid literal for int()" in snap.head_error
        assert snap.get_ok is True
        assert snap.get_status == 200
        assert isinstance(snap.parsed_json, dict)


def test_provider_spec_builders_cover_all_supported_modes() -> None:
    spec_cortensor = build_provider_spec(mode="cortensor")
    assert spec_cortensor.provider_key == "cortensor"
    assert "cortensor" in spec_cortensor.config_dict["providers"]

    spec_portal = build_provider_spec(mode="cortensor-portal")
    assert spec_portal.provider_key == "openai"

    spec_gh = build_provider_spec(mode="github-models")
    assert spec_gh.provider_key == "openai"
    assert spec_gh.base_url == "https://models.github.ai/inference"

    spec_poll = build_provider_spec(mode="pollinations")
    assert spec_poll.provider_key == "openai"
    assert spec_poll.live_triage_only is True

    spec_mock = build_provider_spec(mode="mock", mock_base_url="http://127.0.0.1:9999/v1")
    assert spec_mock.mode == "mock"
    assert spec_mock.live_triage_only is False

    with pytest.raises(ValueError, match="Unsupported provider mode"):
        build_provider_spec(mode="nonexistent-provider")


def test_cli_check_bugs_and_verify_ledger(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rc_bugs = cli_main(["check-bugs"])
    assert rc_bugs == 0
    out_bugs = capsys.readouterr().out
    assert "#1025" in out_bugs
    assert "#1026" in out_bugs
    assert "#1027" in out_bugs

    ledger_path = tmp_path / "cli_ledger.jsonl"
    with LocalFixtureServer() as srv:
        target = srv.target_for("healthy")
        snap = probe_endpoint_with_openminion_fetch(target)
        inv = evaluate_invariants(target, snap, pre_run_commitment_sha256="9" * 64)
        ReceiptLedger(ledger_path).append(
            run_id="run_cli", snapshot=snap, report=inv, verdict_status="healthy"
        )

    rc_verify = cli_main(["verify-ledger", "--ledger-path", str(ledger_path)])
    assert rc_verify == 0
    out_verify = capsys.readouterr().out
    assert "verified=True" in out_verify
    assert "receipts=1" in out_verify
