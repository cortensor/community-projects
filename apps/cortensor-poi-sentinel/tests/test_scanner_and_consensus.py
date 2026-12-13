"""Unit tests for config hygiene scanning, secret redaction, and PoI consensus."""

from __future__ import annotations

import json
from pathlib import Path

from openminion.modules.llm.schemas import LLMRequest, Message

from cortensor_poi_sentinel.mock_router import MockCortensorRouter, MockRouterState
from cortensor_poi_sentinel.scanner import (
    compute_consensus,
    probe_endpoint,
    redact_secrets,
    scan_workspace_hygiene,
)
from cortensor_poi_sentinel.tools import EvidenceLedger, build_sentinel_tools


def test_redact_secrets_masks_tokens() -> None:
    raw = "CORTENSOR_API_KEY=cor_supersecret123456 Bearer tok_abcdefghij sk-1234567890abcdef"
    redacted = redact_secrets(raw)
    assert "cor_supersecret123456" not in redacted
    assert "tok_abcdefghij" not in redacted
    assert "sk-1234567890abcdef" not in redacted
    assert "***REDACTED***" in redacted


def test_scan_clean_sample_workspace() -> None:
    sample_dir = Path(__file__).resolve().parents[1] / "examples" / "sample_cortensor_app"
    findings = scan_workspace_hygiene(sample_dir)
    assert findings == []


def test_scan_detects_security_and_cortensor_config_risks(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text(
        "OPENMINION_DISABLE_SECURITY_POLICY=true\nCORTENSOR_API_KEY=cor_live_secret_998877\n",
        encoding="utf-8",
    )
    (tmp_path / "agents.json").write_text(
        json.dumps(
            {
                "providers": {
                    "cortensor": {
                        "base_url": "http://127.0.0.1:8080/api/v1/chat/completions",
                        "api_key": "cor_inline_hardcoded_12345",
                        "api_mode": "auto",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\ndependencies = ["openminion>=0.1.0"]\n',
        encoding="utf-8",
    )

    findings = scan_workspace_hygiene(tmp_path)
    rule_ids = {item.rule_id for item in findings}
    assert "SEC-DISABLE-POLICY" in rule_ids
    assert "SEC-PLAINTEXT-ENV-KEY" in rule_ids
    assert "SEC-INLINE-CORTENSOR-KEY" in rule_ids
    assert "CORTENSOR-LEGACY-V1-URL" in rule_ids
    assert "OPENMINION-AUTOMODE-CHAT-TRAP" in rule_ids
    assert "CORTENSOR-MISSING-TIMEOUT" in rule_ids
    assert "DEP-UNPINNED-OPENMINION" in rule_ids
    for item in findings:
        assert "cor_live_secret_998877" not in item.message
        assert "cor_inline_hardcoded_12345" not in item.message


def test_probe_and_consensus_unanimous_and_divergent() -> None:
    with MockCortensorRouter() as router:
        samples = [
            probe_endpoint(
                endpoint=router.v2_completions_url,
                prompt='Return JSON {"status":"ok"}',
                session_id=1,
                expected_keys=["status", "network"],
            ),
            probe_endpoint(
                endpoint=router.chat_completions_url,
                prompt='Return JSON {"status":"ok"}',
                session_id=2,
                expected_keys=["status", "network"],
            ),
        ]
        metrics = compute_consensus(samples)
        assert metrics.sample_count == 2
        assert metrics.successful_count == 2
        assert metrics.agreement_ratio == 1.0
        assert metrics.schema_pass_rate == 1.0
        assert metrics.drift_detected is False
        assert metrics.p95_latency_ms >= metrics.median_latency_ms

    divergent_state = MockRouterState(divergent_miner=True)
    with MockCortensorRouter(divergent_state) as router:
        samples = [
            probe_endpoint(
                endpoint=router.v2_completions_url,
                prompt="Check consensus",
                session_id=1,
            ),
            probe_endpoint(
                endpoint=router.v2_completions_url,
                prompt="Check consensus",
                session_id=2,
            ),
        ]
        metrics = compute_consensus(samples)
        assert metrics.sample_count == 2
        assert metrics.agreement_ratio == 0.5
        assert metrics.drift_detected is True


def test_cortensor_provider_recovers_from_urn_pending() -> None:
    from openminion.modules.llm.providers.cortensor.adapter import CortensorProvider

    state = MockRouterState(mode="urn_pending_then_ok", urn_pending_remaining=1)
    with MockCortensorRouter(state) as router:
        provider = CortensorProvider()
        try:
            req = LLMRequest(
                model="gpt-oss-20b",
                messages=[Message(role="user", content="Ping")],
            )
            resp = provider.complete(
                req,
                {
                    "base_url": router.v2_completions_url,
                    "api_mode": "cortensor_completion",
                    "session_id": 1,
                    "result_wait_attempts": 4,
                    "result_wait_interval_seconds": 0.01,
                    "timeout_seconds": 10,
                },
            )
            assert "cortensor-mainnet-alpha" in resp.output_text
            assert len(state.requests) == 2
        finally:
            provider.close()


def test_write_audit_report_rejects_path_traversal(tmp_path: Path) -> None:
    ledger = EvidenceLedger()
    tools = build_sentinel_tools(
        workspace_dir=tmp_path,
        report_dir=tmp_path / "reports",
        ledger=ledger,
    )
    res = json.loads(tools["write_audit_report"]("../escape.md", "bad"))
    assert res["ok"] is False
    assert "basename" in res["error"]
