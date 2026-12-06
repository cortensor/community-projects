"""Tests for CortensorFaultSimulator and CortensorProvider transport edge cases."""

from __future__ import annotations

from openminion.modules.llm.errors import LLMCtlError
from openminion.modules.llm.providers.cortensor.adapter import CortensorProvider
from openminion.modules.llm.schemas import LLMRequest, Message

from cortensor_bridge.simulator import CortensorFaultSimulator
from cortensor_bridge.workbench import default_plugin_dir


def _load_probe_fn():
    import importlib.util

    plugin_py = default_plugin_dir() / "cortensor_bridge.py"
    spec = importlib.util.spec_from_file_location("cortensor_bridge_plugin_sim", plugin_py)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.probe_endpoint


def test_urn_pending_recovery_and_session_failover() -> None:
    req = LLMRequest(
        provider="cortensor",
        model="gpt-oss-20b",
        messages=[Message(role="user", content="ping")],
    )
    with CortensorFaultSimulator("urn_pending_recovery") as sim:
        provider = CortensorProvider()
        try:
            resp = provider.complete(
                req,
                {
                    "base_url": sim.router_base_url,
                    "api_mode": "cortensor_completion",
                    "session_id": 1,
                    "result_wait_attempts": 3,
                    "result_wait_interval_seconds": 0.01,
                },
            )
            assert resp.output_text == "urn-recovered"
            assert len(sim.requests) == 2
        finally:
            provider.close()

    with CortensorFaultSimulator("session_failover") as sim:
        provider = CortensorProvider()
        try:
            resp = provider.complete(
                req,
                {
                    "base_url": sim.router_base_url,
                    "api_mode": "cortensor_completion",
                    "session_ids": [101, 102],
                    "result_wait_attempts": 1,
                    "result_wait_interval_seconds": 0.01,
                },
            )
            assert resp.output_text == "served-by-session-102"
            assert len(sim.requests) == 2
        finally:
            provider.close()


def test_probe_detects_benign_message_envelope_and_sse_non_streaming() -> None:
    probe_endpoint = _load_probe_fn()
    req = LLMRequest(
        provider="cortensor",
        model="gpt-oss-20b",
        messages=[Message(role="user", content="ping")],
    )

    with CortensorFaultSimulator("benign_message_envelope") as sim:
        probe = probe_endpoint(
            {"base_url": sim.router_base_url, "mode": "cortensor_completion"},
            None,
        )
        assert "benign_top_level_message_triggers_cortensor_provider_error" in probe["findings"]
        provider = CortensorProvider()
        try:
            try:
                provider.complete(
                    req,
                    {
                        "base_url": sim.router_base_url,
                        "api_mode": "cortensor_completion",
                        "session_id": 1,
                        "result_wait_attempts": 1,
                        "empty_result_max_attempts": 1,
                    },
                )
                raise AssertionError("Expected LLMCtlError on unpatched CortensorProvider")
            except LLMCtlError as exc:
                assert exc.code == "PROVIDER_ERROR"
                assert "completed" in exc.message
        finally:
            provider.close()

    with CortensorFaultSimulator("sse_non_streaming") as sim:
        probe = probe_endpoint(
            {"base_url": sim.openai_base_url, "mode": "openai_chat"},
            None,
        )
        assert "sse_envelope_on_non_streaming_response" in probe["findings"]
