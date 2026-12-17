"""Tests for Cortensor Router preset against FakeCortensorRouter and upstream issues #1210/#1211."""

from __future__ import annotations

import pytest
from openminion.modules.llm.errors import LLMCtlError
from openminion.modules.llm.providers.cortensor import adapter as cortensor_adapter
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
        "Upstream OpenMinion 0.1.27 bug (openminion/openminion#1210): "
        "CortensorProvider._looks_like_offchain_result_pending "
        "scans serialized assistant answer text for 'not found' when result_urn is present, "
        "misclassifying a valid answer as pending and re-POSTing. "
        "See docs/findings/cortensor-pending-detection-scans-answer-text.md"
    ),
)
def test_upstream_pending_check_ignores_valid_answer_text() -> None:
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
        "Upstream OpenMinion 0.1.27 finding (openminion/openminion#1211): "
        "CortensorProvider._post_with_retries unconditionally re-POSTs the full completion "
        "payload on TIMEOUT without an opt-in gate (contrasting with #888). "
        "See docs/findings/cortensor-resubmits-completion-while-pending.md"
    ),
)
def test_upstream_post_with_retries_does_not_repost_on_timeout_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = {"count": 0}

    def _fake_post(**_kwargs: object) -> dict[str, object]:
        calls["count"] += 1
        raise LLMCtlError("TIMEOUT", "simulated timeout")

    monkeypatch.setattr(cortensor_adapter, "_http_json_post", _fake_post)
    inst = CortensorProvider.__new__(CortensorProvider)
    with pytest.raises(LLMCtlError):
        inst._post_with_retries(
            url="http://127.0.0.1:5010/api/v3/completions",
            payload={"prompt": "test"},
            headers={},
            timeout_seconds=1,
            result_wait_attempts=2,
            result_wait_interval_seconds=0.0,
        )
    assert calls["count"] == 1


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
