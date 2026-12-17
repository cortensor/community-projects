"""`starter doctor` checks against a mocked network: each trap gets the right verdict and fix."""

from __future__ import annotations

import json
from typing import Any, Callable

import httpx
import pytest

from cortensor_starter import preflight
from cortensor_starter.paths import StarterPaths
from cortensor_starter.preflight import FAIL, INFO, OK, WARN, Check, DoctorContext

STATUS = {
    "window": {"range": "24h"},
    "summary": {
        "requests_total": 502,
        "requests_completed": 226,
        "success_rate": 0.45,
        "p50_latency_ms": 17600,
        "p95_latency_ms": 436600,
    },
    "status": {"state": "degraded", "headline": "Partial service disruption"},
}
ABOUT = {
    "trial_enabled": True,
    "trial_limits": {"max_requests": 1, "window_seconds": 900},
    "trial_session_defaults": {"completion": 133},
    "additional_info": {"chain": {"latest_block_age_seconds": 4}, "network": {"name": "mainnet1"}},
}


def network(overrides: dict[str, Callable[[httpx.Request], httpx.Response]] | None = None) -> httpx.Client:
    """A client whose every known endpoint answers like the real service did on 2026-12-14."""
    routes: dict[str, Callable[[httpx.Request], httpx.Response]] = {
        "/api/tags": lambda r: httpx.Response(200, json={"models": [{"name": "llama3.1:8b"}]}),
        "/api/show": lambda r: httpx.Response(200, json={"capabilities": ["completion", "tools"]}),
        "/api/ps": lambda r: httpx.Response(200, json={"models": []}),
        "/public/stats/summary": lambda r: httpx.Response(200, json=STATUS),
        "/api/v1/about": lambda r: httpx.Response(200, json=ABOUT),
        "/rate_limit": lambda r: httpx.Response(200, json={"resources": {"search": {"remaining": 9, "limit": 10}}}),
        "/v1/models": lambda r: httpx.Response(200, json={"data": [{"id": "oss-20b"}]}, headers={"x-request-id": "req-1"}),
    }
    routes.update(overrides or {})

    def handler(request: httpx.Request) -> httpx.Response:
        route = routes.get(request.url.path)
        return route(request) if route else httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(handler))


def write_config(paths: StarterPaths, model: str = "llama3.1:8b", process_mode: str = "single-process") -> None:
    paths.config.parent.mkdir(parents=True, exist_ok=True)
    config: dict[str, Any] = {
        "runtime": {"process_mode": process_mode, "ipc_port": 1},
        "agents": {
            "offline": {"provider": "echo"},
            "local": {"provider": "ollama", "model_connections": {"ollama": {"models": [model]}}},
        },
    }
    paths.config.write_text(json.dumps(config), encoding="utf-8")


def ctx_for(paths: StarterPaths, env: dict[str, str] | None = None, client: httpx.Client | None = None) -> DoctorContext:
    return DoctorContext(paths=paths, env=env or {}, client=client)


def by_name(results: list[Check]) -> dict[str, Check]:
    return {check.name: check for check in results}


def test_healthy_machine_has_nothing_to_fix(project: StarterPaths):
    write_config(project)
    results = by_name(preflight.run_checks(ctx_for(project, client=network())))
    assert results["Project config"].status == OK
    assert results["Ollama"].status == OK
    assert results["Local model"].status == OK
    assert not [check for check in results.values() if check.status == FAIL]


def test_a_model_on_ollamas_default_window_gets_a_warning(project: StarterPaths):
    write_config(project)
    ctx = ctx_for(project, client=network())  # /api/show has no num_ctx, as a plain pull does
    preflight.check_ollama(ctx)
    preflight.check_local_model(ctx)
    check = preflight.check_context_window(ctx)
    assert check.status == WARN
    assert "4,366 to 4,468 tokens" in check.detail
    assert "llama3.1:8b-ctx8k" in check.fix and "OLLAMA_CONTEXT_LENGTH=8192" in check.fix


def test_a_model_with_an_8k_window_passes(project: StarterPaths):
    write_config(project, model="llama3.1:8b-ctx8k")
    show = {"capabilities": ["completion", "tools"], "parameters": "num_ctx                        8192\nstop \"<|eot_id|>\""}
    client = network(
        {
            "/api/tags": lambda r: httpx.Response(200, json={"models": [{"name": "llama3.1:8b-ctx8k"}]}),
            "/api/show": lambda r: httpx.Response(200, json=show),
        }
    )
    ctx = ctx_for(project, client=client)
    preflight.check_ollama(ctx)
    preflight.check_local_model(ctx)
    check = preflight.check_context_window(ctx)
    assert check.status == OK and "8,192-token window" in check.detail


def test_configured_model_that_is_not_pulled_fails_with_the_pull_command(project: StarterPaths):
    write_config(project, model="llama3.1")  # what `openminion config init --provider ollama` writes
    ctx = ctx_for(project, client=network())
    preflight.check_ollama(ctx)
    check = preflight.check_local_model(ctx)
    assert check.status == FAIL
    assert "ollama pull llama3.1" in check.fix
    assert "llama3.1:8b" in check.fix  # suggests what is actually pulled


def test_model_without_tool_calling_is_flagged(project: StarterPaths):
    write_config(project)
    client = network({"/api/show": lambda r: httpx.Response(200, json={"capabilities": ["completion"]})})
    ctx = ctx_for(project, client=client)
    preflight.check_ollama(ctx)
    assert preflight.check_local_model(ctx).status == WARN


def test_ollama_down_is_a_clear_failure(project: StarterPaths):
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    check = preflight.check_ollama(ctx_for(project, client=network({"/api/tags": refuse})))
    assert check.status == FAIL
    assert "ollama serve" in check.fix


def test_daemon_mode_config_points_at_the_session_ownership_bug(project: StarterPaths):
    write_config(project, process_mode="daemon")
    check = preflight.check_config(ctx_for(project))
    assert check.status == WARN
    assert check.ref.endswith("/603")


def test_bracketed_no_proxy_is_caught(project: StarterPaths):
    check = preflight.check_proxy_env(ctx_for(project, env={"NO_PROXY": "localhost,[::1]"}))
    assert check.status == WARN
    assert check.ref.endswith("/834")


def test_router_url_without_session_fails_because_openminion_would_use_session_1(project: StarterPaths):
    check = preflight.check_router(ctx_for(project, env={"CORTENSOR_ROUTER_URL": "http://127.0.0.1:5010"}))
    assert check.status == FAIL
    assert check.ref.endswith("/1133")


def test_router_session_1_is_a_warning(project: StarterPaths):
    env = {"CORTENSOR_ROUTER_URL": "http://127.0.0.1:5010", "CORTENSOR_SESSION_ID": "1"}
    assert preflight.check_router(ctx_for(project, env=env)).status == WARN


def test_unconfigured_router_reports_the_public_trial(project: StarterPaths):
    check = preflight.check_router(ctx_for(project, client=network()))
    assert check.status == INFO
    assert "1 trial request(s) per 15 min" in check.detail
    assert "session 133" in check.detail


def test_rejected_portal_key_fails_and_keeps_the_request_id(project: StarterPaths):
    client = network({"/v1/models": lambda r: httpx.Response(401, headers={"x-request-id": "req-401"})})
    check = preflight.check_portal_key(ctx_for(project, env={"CORTENSOR_API_KEY": "bad"}, client=client))
    assert check.status == FAIL
    assert "req-401" in check.detail


def test_accepted_portal_key_lists_models(project: StarterPaths):
    check = preflight.check_portal_key(ctx_for(project, env={"CORTENSOR_API_KEY": "good"}, client=network()))
    assert check.status == OK
    assert "oss-20b" in check.detail


def test_portal_health_turns_success_rate_into_turn_odds(project: StarterPaths):
    check = preflight.check_portal_health(ctx_for(project, client=network()))
    assert check.status == WARN
    assert "226 of 502" in check.detail
    assert "0.2%" in check.detail  # 0.45 ** 8
    assert check.ref.endswith("/888")


def test_portal_health_uses_your_receipts_when_you_have_them(project: StarterPaths):
    project.receipts.parent.mkdir(parents=True, exist_ok=True)
    rows = [{"outcome": "ok", "tool_calls": 1, "llm_calls": 4}, {"outcome": "ok", "tool_calls": 2, "llm_calls": 6}]
    project.receipts.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
    check = preflight.check_portal_health(ctx_for(project, client=network()))
    assert "about 5 model calls (your average over 2 tool turn(s))" in check.detail


def test_offline_mode_makes_no_network_calls(project: StarterPaths):
    write_config(project)
    results = preflight.run_checks(ctx_for(project, client=None))
    names = by_name(results)
    assert names["Ollama"].status == INFO
    assert names["Portal health"].status == INFO
    assert names["GitHub API"].status == INFO


def test_a_crashing_check_never_hides_the_others(project: StarterPaths, monkeypatch: pytest.MonkeyPatch):
    def boom(ctx: DoctorContext) -> Check:
        raise RuntimeError("bad check")

    monkeypatch.setattr(preflight, "CHECKS", [boom, preflight.check_python])
    results = preflight.run_checks(ctx_for(project))
    assert results[0].status == WARN and "bad check" in results[0].detail
    assert results[1].name == "Python"
