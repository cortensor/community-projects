"""Exercise the real dashboard handlers using only the loopback interface."""

import threading
from copy import deepcopy

import httpx
import pytest

import web


@pytest.fixture
def local(monkeypatch):
    async def no_model(*args, **kwargs):
        pytest.fail("Unexpected live inference")

    monkeypatch.setattr(web, "run_triage_with_details", no_model)
    with web.ThreadingHTTPServer(("127.0.0.1", 0), web.TriageHandler) as server:
        worker = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.02}
        )
        worker.start()
        try:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{server.server_port}", trust_env=False
            ) as client:
                yield client
        finally:
            server.shutdown()
            worker.join()


def test_offline_ownership_and_release(local):
    assert "Replay snapshot" in local.get("/").text
    response = local.get("/api/recordings")
    assert response.status_code == 200
    rows = response.json()
    assert len(rows) == len(web.demo())
    assert [(r["issue"]["issue_number"], r["routing"]["action"]) for r in rows[:2]] == [
        (1236, "Investigate"),
        (1236, "Coordinate"),
    ]
    assert (
        next(r for r in rows if r["issue"]["issue_number"] == 875)["routing"]["action"]
        == "Verify release"
    )
    assert all(
        "session_id" not in r["runtime"] and "body_preview" not in r["issue"]
        for r in rows
    )


@pytest.mark.parametrize("field", ["raw_llm_reply", "verification"])
def test_invalid_replay_is_not_served(local, monkeypatch, field):
    data = web.demo()[0]
    data[field] = "{}" if field == "raw_llm_reply" else {"status": "fallback"}
    monkeypatch.setattr(web, "demo", lambda: [data])
    result = local.get("/api/recordings")
    assert result.status_code == 422 and "run_id" not in result.text


def test_job_uses_same_routing(monkeypatch):
    original = next(d for d in web.demo() if d["issue"]["issue_number"] == 875)

    async def recorded(*args, **kwargs):
        return deepcopy(original)

    monkeypatch.setattr(web, "run_triage_with_details", recorded)
    monkeypatch.setattr(web, "JOBS", {"sample": {"logs": []}})
    web._run_job("sample", "openminion/openminion", 875)
    job = web.JOBS["sample"]
    assert job["status"] == "done"
    assert job["result"]["routing"]["action"] == "Verify release"
    assert job["result"]["report"] == original["report"]


@pytest.mark.parametrize("status", ["fallback", "conflict"])
def test_unverified_results_never_get_actions(status):
    data = web.demo()[0]
    data["verification"]["status"] = status
    assert "routing" not in web.with_routing(data)
