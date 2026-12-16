"""Tests for Cortensor Router preset against FakeCortensorRouter (B-F2 and B-F3)."""

from __future__ import annotations

import inspect
from pathlib import Path

import pytest
from openminion.modules.llm.providers.cortensor.adapter import CortensorProvider

from promise_ledger.presets import build_preset_config, default_base_config_path
from tests.fakes.fake_router import FakeCortensorRouter


def test_cortensor_router_preset_targets_configured_url() -> None:
    import json

    base_cfg = json.loads(default_base_config_path().read_text(encoding="utf-8"))
    cfg = build_preset_config(
        "cortensor-router",
        base_config=base_cfg,
        memory_enabled=False,
        base_url_override="http://127.0.0.1:5010",
    )
    mc = cfg["agents"]["ledger"]["model_connections"][0]
    assert mc["provider"] == "cortensor"
    assert mc["provider_config_overrides"]["base_url"] == "http://127.0.0.1:5010"


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Upstream OpenMinion 0.1.27 bug B-F2 (openminion/openminion#1210): "
        "CortensorProvider._looks_like_offchain_result_pending "
        "scans serialized assistant answer text for 'not found' when result_urn is present, "
        "misclassifying a valid answer as pending and re-POSTing. "
        "See docs/findings/cortensor-pending-detection-scans-answer-text.md"
    ),
)
def test_upstream_bf2_not_found_in_answer_text_is_not_pending() -> None:
    payload = {
        "result_urn": "urn:blob:week3-runbook",
        "choices": [
            {
                "message": {
                    "content": "The draft runbook was not found in the shared folder."
                }
            }
        ],
    }
    inst = CortensorProvider.__new__(CortensorProvider)
    assert inst._looks_like_offchain_result_pending(payload) is False


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Upstream OpenMinion 0.1.27 bug B-F3 (openminion/openminion#1211): "
        "CortensorProvider._post_with_retries "
        "re-POSTs the full completion request instead of polling /api/v3/offchain/result "
        "when offchain result is pending or timed out. "
        "See docs/findings/cortensor-resubmits-completion-while-pending.md"
    ),
)
def test_upstream_bf3_post_with_retries_polls_offchain_endpoint(spaced_tmp_dir: Path) -> None:
    _ = spaced_tmp_dir
    src = inspect.getsource(CortensorProvider._post_with_retries)
    assert "/api/v3/offchain/result" in src


def test_fake_router_counts_requests_cleanly() -> None:
    payload = {
        "result_urn": "urn:blob:x",
        "choices": [{"message": {"content": "The draft runbook was not found."}}],
    }
    with FakeCortensorRouter(payload) as router:
        import urllib.request

        req = urllib.request.Request(
            f"{router.base_url}/api/v3/completions",
            data=b'{"prompt":"test"}',
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert resp.status == 200
        assert router.hits["/api/v3/completions"] == 1
        assert router.total_hits() == 1
