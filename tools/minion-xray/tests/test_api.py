"""Offline integration tests for the FastAPI app, WebSocket hub, desktop and CLI."""

from __future__ import annotations

import json
import re
import socket
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from minion_xray import __version__ as xray_version
from minion_xray import cli, desktop
from minion_xray.models import WSEvent, WSEventType
from minion_xray.runtime.doctor import DoctorWorkflowError
from minion_xray.server import WSHub, create_app


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    app = create_app(
        data_dir=tmp_path / "data",
        db_path=tmp_path / "data" / "minion_xray.db",
        workspace_dir=tmp_path / "workspace",
        proxy_port=9123,
        provider_override="echo",
    )
    with TestClient(app) as test_client:
        yield test_client


def test_health_returns_versions_and_port(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok" and body["version"] == xray_version
    assert body["openminion_version"] and body["proxy_port"] == 9123


def test_settings_masking_and_registry_sync(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for env_name in ("CUSTOM_API_KEY", "OPENCODE_API_KEY", "DEEPSEEK_API_KEY"):
        monkeypatch.delenv(env_name, raising=False)
    initial = client.get("/api/settings")
    assert initial.status_code == 200
    initial_body = initial.json()
    assert "api_key" not in initial_body["settings"] and len(initial_body["presets"]) == 8
    preset_ids = {item["preset"] for item in initial_body["presets"]}
    assert "opencode_go" in preset_ids and "openrouter" not in preset_ids
    assert set(initial_body["preset_profiles"]) == preset_ids
    assert "openrouter" not in initial_body["preset_profiles"]
    payload = {
        "preset": "custom",
        "model": "gpt-xray-test",
        "upstream_base_url": "http://127.0.0.1:9999/v1",
        "custom_label": "My Gateway",
        "api_key": "sk-super-secret-9876",
        "workspace_dir": str(tmp_path / "ws"),
        "permission_mode": "ask",
    }
    saved = client.put("/api/settings", json=payload)
    assert saved.status_code == 200
    body = saved.json()
    assert body["settings"]["api_key_masked"].endswith("9876")
    assert "sk-super-secret-9876" not in saved.text and body["settings"]["has_api_key"] is True
    assert "custom_label" not in body["settings"]
    custom_profile = body["preset_profiles"]["custom"]
    assert custom_profile == {
        "preset": "custom",
        "model": "gpt-xray-test",
        "upstream_base_url": "http://127.0.0.1:9999/v1",
        "custom_label": "My Gateway",
        "api_key_masked": body["settings"]["api_key_masked"],
        "has_api_key": True,
    }
    services = client.app.state.services  # type: ignore[attr-defined]
    assert services.registry.get_upstream("custom") == "http://127.0.0.1:9999/v1"
    switched = client.put(
        "/api/settings",
        json={
            "preset": "opencode_go",
            "model": "deepseek-v4.1-flash",
            "upstream_base_url": "https://opencode.ai/inference/go/openai/v1",
            "api_key": "",
            "workspace_dir": str(tmp_path / "ws"),
            "permission_mode": "ask",
        },
    )
    assert switched.status_code == 200
    switched_body = switched.json()
    assert switched_body["settings"]["preset"] == "opencode_go"
    preserved = switched_body["preset_profiles"]["custom"]
    assert preserved["model"] == "gpt-xray-test"
    assert preserved["upstream_base_url"] == "http://127.0.0.1:9999/v1"
    assert preserved["custom_label"] == "My Gateway"
    assert preserved["has_api_key"] is True and preserved["api_key_masked"].endswith("9876")
    assert switched_body["preset_profiles"]["opencode_go"]["has_api_key"] is False
    assert services.registry.get_upstream("custom") == "http://127.0.0.1:9999/v1"
    assert (
        services.registry.get_upstream("opencode_go")
        == "https://opencode.ai/inference/go/openai/v1"
    )
    refreshed = client.get("/api/settings").json()
    assert refreshed["preset_profiles"]["custom"]["model"] == "gpt-xray-test"
    assert "sk-super-secret-9876" not in json.dumps(refreshed)


def test_startup_registers_all_saved_upstreams(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    settings = {
        "preset": "deepseek",
        "model": "deepseek-chat",
        "upstream_base_url": "https://api.deepseek.com/v1",
        "workspace_dir": str(tmp_path / "ws"),
        "permission_mode": "ask",
        "preset_configs": {
            "deepseek": {
                "model": "deepseek-chat",
                "upstream_base_url": "https://api.deepseek.com/v1",
                "custom_label": "",
            },
            "custom": {
                "model": "saved-model",
                "upstream_base_url": "http://127.0.0.1:9999/v1",
                "custom_label": "Saved",
            },
        },
    }
    (data_dir / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
    app = create_app(
        data_dir=data_dir,
        db_path=data_dir / "minion_xray.db",
        workspace_dir=tmp_path / "ws",
        proxy_port=9124,
        provider_override="echo",
    )
    with TestClient(app) as test_client:
        services = test_client.app.state.services  # type: ignore[attr-defined]
        assert services.registry.get_upstream("custom") == "http://127.0.0.1:9999/v1"
        body = test_client.get("/api/settings").json()
        assert body["preset_profiles"]["custom"]["model"] == "saved-model"
        assert body["preset_profiles"]["custom"]["custom_label"] == "Saved"


def test_demo_load_and_runs_crud(client: TestClient) -> None:
    loaded = client.post("/api/demo/load")
    assert loaded.status_code == 200
    assert {item["run_id"] for item in loaded.json()} == {"demo-bloat-tax", "demo-cache-bust"}
    listed = client.get("/api/runs")
    assert listed.status_code == 200
    assert {"demo-bloat-tax", "demo-cache-bust"} <= {item["run_id"] for item in listed.json()}
    bloat = client.get("/api/runs/demo-bloat-tax")
    assert bloat.status_code == 200 and bloat.json()["run_id"] == "demo-bloat-tax"
    detail = bloat.json()
    assert detail["run_id"] == "demo-bloat-tax"
    assert len(detail["calls"]) > 0 and len(detail["findings"]) > 0
    assert client.get("/api/runs/demo-cache-bust").status_code == 200
    created = client.post("/api/runs", json={"title": "Integration Run"})
    assert created.status_code == 200
    summary = created.json()
    assert summary["run_id"] and summary["session_id"] and summary["title"] == "Integration Run"
    default_run = client.post("/api/runs")
    assert default_run.status_code == 200 and default_run.json()["title"] == "New Session"
    assert client.get("/api/runs/missing-run").status_code == 404
    deleted = client.delete(f"/api/runs/{summary['run_id']}")
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True, "run_id": summary["run_id"]}
    assert client.delete(f"/api/runs/{summary['run_id']}").status_code == 404


def test_openminion_diagnostics_offline(client: TestClient) -> None:
    response = client.get("/api/openminion/diagnostics")
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body["runtime_posture"], dict) and "error" not in body["runtime_posture"]
    assert isinstance(body["tool_inventory_report"], (dict, list))


def test_workbench_turn_streams_over_websocket(client: TestClient) -> None:
    with client.websocket_connect("/ws/events") as ws:
        time.sleep(0.05)
        accepted = client.post(
            "/api/workbench/turn",
            json={"message": "hello minion xray", "permission_mode": "read_only"},
        )
        assert accepted.status_code == 200
        turn = accepted.json()
        assert turn["status"] == "accepted"
        events: list[dict[str, Any]] = []
        for _ in range(200):
            event = ws.receive_json()
            events.append(event)
            if event.get("type") == "workbench.completed":
                break
    chunks = [event for event in events if event["type"] == "workbench.chunk"]
    completed = [event for event in events if event["type"] == "workbench.completed"]
    assert chunks and completed
    assert any(chunk["payload"].get("kind") == "final_text" for chunk in chunks)
    payload = completed[-1]["payload"]
    assert payload["turn_id"] == turn["turn_id"] and payload["errors"] == []
    assert "hello minion xray" in payload["final_text"]


def test_workbench_errors_and_diagnose_endpoints(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    approval = client.post("/api/workbench/approvals/unknown-id", json={"decision": "allow_once"})
    assert approval.status_code == 404
    assert client.post("/api/workbench/cancel/unknown-turn").status_code == 404
    missing = client.post("/api/diagnose/missing-run", json={"export_patch": False})
    assert missing.status_code == 404
    calls: list[tuple[str, bool]] = []
    doctor = client.app.state.services.doctor  # type: ignore[union-attr]
    monkeypatch.setattr(
        doctor,
        "start_diagnosis_async",
        lambda rid, *, export_patch=False: calls.append((rid, export_patch)),
    )
    first = client.post("/api/runs", json={"title": "Diagnose One"}).json()["run_id"]
    started = client.post(f"/api/diagnose/{first}", json={"export_patch": True})
    assert started.status_code == 202
    assert started.json() == {"run_id": first, "status": "running", "export_patch": True}
    second = client.post("/api/runs", json={"title": "Diagnose Two"}).json()["run_id"]
    started_default = client.post(f"/api/diagnose/{second}")
    assert started_default.status_code == 202
    assert started_default.json()["export_patch"] is False
    assert calls == [(first, True), (second, False)]


def test_static_spa_and_missing_build(tmp_path: Path) -> None:
    app = create_app(
        data_dir=tmp_path / "data",
        db_path=tmp_path / "data" / "minion_xray.db",
        workspace_dir=tmp_path / "workspace",
        provider_override="echo",
    )
    with TestClient(app) as client:
        root = client.get("/")
        assert root.status_code == 200 and "Minion X-Ray" in root.text
        asset_match = re.search(r"/assets/[^\"']+\.js", root.text)
        assert asset_match is not None
        assert client.get(asset_match.group(0)).status_code == 200
        spa = client.get("/runs/demo-bloat-tax")
        assert spa.status_code == 200 and "Minion X-Ray" in spa.text
        missing = client.get("/api/does-not-exist")
        assert missing.status_code == 404 and "Minion X-Ray" not in missing.text
        assert client.get("/proxy").status_code == 404
    empty_app = create_app(
        data_dir=tmp_path / "d2",
        db_path=tmp_path / "d2" / "x.db",
        workspace_dir=tmp_path / "w2",
        static_dir=tmp_path / "no-static",
        provider_override="echo",
    )
    with TestClient(empty_app) as client:
        response = client.get("/")
        assert response.status_code == 503
        assert "Frontend build not found" in response.json()["detail"]


def test_ws_hub_publish_without_loop_is_safe() -> None:
    hub = WSHub()
    event = WSEvent(
        type=WSEventType.WORKBENCH_CHUNK,
        ts="2026-01-01T00:00:00Z",
        run_id="run_1",
        payload={"kind": "status"},
    )
    hub.publish_sync(event)
    hub.publish_from_thread(None, event)
    assert hub.client_count == 0


def test_desktop_port_health_and_launch(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen(1)
        taken = int(busy.getsockname()[1])
        fallback = desktop.find_free_port(taken)
        assert fallback != taken and 1 <= fallback <= 65535
    assert desktop.find_free_port(taken) == taken

    calls: list[str] = []

    class _Response:
        status_code = 200

    def _fake_get(url: str, timeout: float) -> _Response:
        calls.append(url)
        return _Response()

    monkeypatch.setattr(desktop.httpx, "get", _fake_get)
    assert desktop.wait_for_health(9123, timeout_s=0.2) is True
    assert calls[0] == "http://127.0.0.1:9123/api/health"

    def _raise_get(url: str, timeout: float) -> Any:
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(desktop.httpx, "get", _raise_get)
    assert desktop.wait_for_health(9123, timeout_s=0.05) is False

    created: list[dict[str, Any]] = []
    servers: list[Any] = []

    class _FakeServer:
        def __init__(self, config: Any) -> None:
            self.config = config
            self.should_exit = False
            self.install_signal_handlers = lambda: None
            servers.append(self)

        def run(self) -> None:
            return None

    def _fake_create(**kwargs: Any) -> object:
        created.append(kwargs)
        return object()

    monkeypatch.setattr(desktop, "create_app", _fake_create)
    monkeypatch.setattr(desktop.uvicorn, "Server", _FakeServer)
    monkeypatch.setattr(desktop, "wait_for_health", lambda port, **kw: True)
    monkeypatch.setattr(desktop, "_run_webview", lambda url: False)
    browser_calls: list[tuple[str, bool]] = []
    monkeypatch.setattr(
        desktop,
        "_run_browser_mode",
        lambda server, thread, url, open_browser: (browser_calls.append((url, open_browser)), 0)[1],
    )
    port = desktop.find_free_port(0)
    code = desktop.launch_app(
        port=port,
        preload_demo=True,
        data_dir=tmp_path / "data",
        workspace_dir=tmp_path / "ws",
        open_browser=False,
    )
    assert code == 0
    assert created[0]["proxy_port"] == port and created[0]["preload_demo"] is True
    assert servers[0].config.port == port and servers[0].should_exit is True
    assert browser_calls == [(f"http://127.0.0.1:{port}", False)]


def test_cli_help_start_and_demo(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main([]) == 0 and "usage: minion-xray" in capsys.readouterr().out
    assert cli.main(["-h"]) == 0 and "start" in capsys.readouterr().out
    captured: list[dict[str, Any]] = []
    monkeypatch.setattr(cli, "launch_app", lambda **kwargs: (captured.append(kwargs), 0)[1])
    args = ["start", "--port", "9001", "--web", "--demo", "--no-browser"]
    args += ["--data-dir", str(tmp_path / "d"), "--workspace", str(tmp_path / "w")]
    assert cli.main(args) == 0
    assert captured[0]["port"] == 9001 and captured[0]["web_only"] is True
    assert captured[0]["preload_demo"] is True and captured[0]["open_browser"] is False
    assert captured[0]["data_dir"] == tmp_path / "d"
    assert captured[0]["workspace_dir"] == tmp_path / "w"
    assert cli.main(["demo", "--web", "--no-browser"]) == 0
    assert captured[1]["port"] == 8787 and captured[1]["web_only"] is True
    assert captured[1]["preload_demo"] is True and captured[1]["open_browser"] is False


def test_cli_wrap_delegates(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    captured: list[tuple[list[str], dict[str, Any]]] = []
    monkeypatch.setattr(
        cli,
        "run_wrapped_command",
        lambda command, **kwargs: (captured.append((list(command), kwargs)), 7)[1],
    )
    args = ["wrap", "--preset", "openai", "--upstream-base-url", "http://up/v1", "--title", "T"]
    args += ["--db-path", str(tmp_path / "x.db"), "--", "echo", "hi"]
    assert cli.main(args) == 7
    command, kwargs = captured[0]
    assert command == ["echo", "hi"] and kwargs["preset"] == "openai"
    assert kwargs["upstream_base_url"] == "http://up/v1"
    assert kwargs["db_path"] == tmp_path / "x.db" and kwargs["title"] == "T"
    assert cli.main(["wrap", "--preset", "openai", "--"]) == 2


@pytest.mark.parametrize("fail", [False, True])
def test_cli_diagnose(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    fail: bool,
) -> None:
    created: list[dict[str, Any]] = []
    shutdowns: list[bool] = []

    class _FakeReport:
        def model_dump(self, mode: str = "json") -> dict[str, Any]:
            return {"run_id": "demo-bloat-tax", "health_score": 88}

    class _FakeDoctor:
        def __init__(self, **kwargs: Any) -> None:
            created.append(kwargs)

        def diagnose_run(self, run_id: str, *, export_patch: bool = False) -> Any:
            assert run_id == "demo-bloat-tax" and export_patch is True
            if fail:
                raise DoctorWorkflowError("RUN_NOT_FOUND", "Unknown run_id")
            return _FakeReport()

        def shutdown(self) -> None:
            shutdowns.append(True)

    monkeypatch.setattr(cli, "DoctorWorkflow", _FakeDoctor)
    data_dir = tmp_path / "diagnose-data"
    code = cli.main(["diagnose", "demo-bloat-tax", "--data-dir", str(data_dir), "--export-patch"])
    captured = capsys.readouterr()
    if fail:
        assert code == 1 and "RUN_NOT_FOUND" in captured.err
    else:
        assert code == 0 and json.loads(captured.out)["health_score"] == 88
    assert shutdowns == [True]
    assert created[0]["store"] is not None and (data_dir / "minion_xray.db").exists()


def test_lifespan_releases_db_handles_on_windows(tmp_path: Path) -> None:
    db_file = tmp_path / "data" / "handle_test.db"
    app = create_app(
        data_dir=tmp_path / "data",
        db_path=db_file,
        workspace_dir=tmp_path / "workspace",
        provider_override="echo",
    )
    with TestClient(app) as test_client:
        assert test_client.post("/api/runs", json={"title": "Handle Test"}).status_code == 200
    db_file.unlink()
    assert not db_file.exists()
