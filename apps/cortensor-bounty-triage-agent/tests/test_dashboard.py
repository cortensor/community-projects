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
    assert len(rows) == len(web.demo()) + 1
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


def test_replay_has_the_source_comment_and_related_pr(local):
    rows = local.get("/api/recordings").json()
    case = next(d for d in rows if d["issue"]["issue_number"] == 1245)
    assert case["routing"]["action"] == "Coordinate"
    links = case["routing"]["discussion"]
    assert len(links) == 1
    assert links[0]["url"] == (
        "https://github.com/openminion/openminion/issues/1245#issuecomment-7806224857"
    )
    assert case["timeline"]["references"] == [{"number": 1246, "state": "open"}]
    page = local.get("/queue").text
    assert links[0]["url"] in page and "/pull/1246" in page
    assert "competing_samples" not in case["issue"]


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


def test_dashboard_checks_prs_and_preserves_underlying_verdict(local, monkeypatch):
    original = next(d for d in web.demo() if d["issue"]["issue_number"] == 1268)
    audit = original.pop("timeline")
    audit["references"] = [{"number": 42, "state": "open"}]

    async def recorded(*args, **kwargs):
        return deepcopy(original)

    monkeypatch.setattr(web, "run_triage_with_details", recorded)
    monkeypatch.setattr(web, "fetch_timeline", lambda *args: audit)
    payload = {"repo": "openminion/openminion", "issue": 1268}
    before = local.post("/api/triage", json=payload).json()
    after = local.post("/api/triage", json={**payload, "check_prs": True}).json()
    assert before["routing"]["action"] == "Investigate"
    assert after["routing"]["action"] == "Coordinate"
    assert before["report"] == after["report"] == original["report"]


def test_failed_timeline_never_recommends_investigation(monkeypatch):
    async def recorded(*args, **kwargs):
        return next(d for d in web.demo() if d["issue"]["issue_number"] == 1268)

    def unavailable(*args):
        raise TimeoutError("hidden details")

    monkeypatch.setattr(web, "run_triage_with_details", recorded)
    monkeypatch.setattr(web, "fetch_timeline", unavailable)
    monkeypatch.setattr(web, "JOBS", {"sample": {"logs": [], "result": None}})
    web._run_job("sample", "openminion/openminion", 1268, True)
    job = web.JOBS["sample"]
    assert job["status"] == "error" and job["result"] is None
    assert (
        "timeline incomplete" in job["error"] and "hidden details" not in job["error"]
    )


def test_reject_non_boolean_choice_before_live_request(local):
    response = local.post(
        "/api/triage/start",
        json={"repo": "demo/repo", "issue": 42, "check_prs": "false"},
    )
    assert response.status_code == 400


def test_real_overlap_changes_action_without_rewriting_verdict(local):
    rows = local.get("/api/recordings").json()
    overlap = next(
        r for r in rows if r["issue"]["repo"] == "Feel-ix-343/markdown-oxide"
    )
    assert overlap["issue"]["issue_number"] == 418
    assert overlap["timeline"]["references"] == [{"number": 609, "state": "open"}]
    assert overlap["routing"]["action"] == "Coordinate"
    assert overlap["report"]["verdict"] == "GO"
    overlap.pop("timeline")
    assert web.with_routing(overlap)["routing"]["action"] == "Investigate"


def test_fallback_skips_optional_timeline_and_stays_unranked(local, monkeypatch):
    async def fallback(*args, **kwargs):
        return {"verification": {"status": "fallback"}}

    def no_lookup(*args):
        pytest.fail("A rule estimate cannot be promoted by a timeline")

    monkeypatch.setattr(web, "run_triage_with_details", fallback)
    monkeypatch.setattr(web, "fetch_timeline", no_lookup)
    response = local.post(
        "/api/triage",
        json={"repo": "openminion/openminion", "issue": 1268, "check_prs": True},
    )
    assert response.json() == {"verification": {"status": "fallback"}}


def test_diagnostic_summary_and_path_cleanup(local, monkeypatch):
    def fake_run(cmd, **kwargs):
        assert "-q" in cmd and "-v" not in cmd
        return web.subprocess.CompletedProcess(
            cmd, 0, f"{web.Path.home()}/local/notes\n3 passed in 1.01s\n", ""
        )

    monkeypatch.setattr(web.subprocess, "run", fake_run)
    result = local.get("/api/pytest").json()
    assert result["summary"] == "3 passed in 1.01s"
    assert str(web.Path.home()) not in result["output"]


def test_verify_summary_explains_platform_skip(local, monkeypatch):
    def fake_run(cmd, **kwargs):
        assert cmd[-1] == "verify.py"
        return web.subprocess.CompletedProcess(
            cmd,
            0,
            "Replay | 9 distinct final runs | 8 issues\n"
            "#1240 SKIP requires Windows with China Standard Time\n"
            "SDK | 19 of 20 reports reproduced the recorded behavior\n",
            "",
        )

    monkeypatch.setattr(web.subprocess, "run", fake_run)
    summary = local.get("/api/verify").json()["summary"]
    assert "19 of 20" in summary and "#1240 SKIP" in summary


def test_diagnostic_failures_do_not_display_pass(local, monkeypatch):
    def fake_run(cmd, **kwargs):
        return web.subprocess.CompletedProcess(
            cmd, 1, "partial output", "verification failed"
        )

    monkeypatch.setattr(web.subprocess, "run", fake_run)
    result = local.get("/api/verify").json()
    assert result["returncode"] == 1
    assert "Check failed" in result["summary"]
    assert "verification failed" in result["output"]


def test_diagnostic_timeout_is_visible_and_retryable(local, monkeypatch):
    def fake_run(cmd, **kwargs):
        raise web.subprocess.TimeoutExpired(cmd, kwargs["timeout"])

    monkeypatch.setattr(web.subprocess, "run", fake_run)
    result = local.get("/api/repro")
    assert result.status_code == 504 and "Timed out" in result.json()["error"]


@pytest.mark.parametrize(
    "payload",
    [
        {"repo": "demo/repo"},
        {"repo": "demo/repo", "issue": 1.5},
        {"repo": "demo/repo", "issue": True},
        {"repo": "demo/repo", "issue": 0},
        {"repo": "missing-owner", "issue": 11},
    ],
)
def test_no_default_or_rounded_issue(local, monkeypatch, payload):
    monkeypatch.setattr(web, "JOBS", {})
    for path in ("/api/triage", "/api/triage/start"):
        response = local.post(path, json=payload)
        assert response.status_code == 400
        assert "positive integer" in response.json()["error"]
    assert web.JOBS == {}


def test_timeline_rate_limit_keeps_wait_time_and_withholds_action(local, monkeypatch):
    async def recorded(*args, **kwargs):
        return web.demo()[0]

    def limited(*args):
        httpx.Response(
            429,
            request=httpx.Request("GET", "https://api.github.com/repos/org/repo/issues/1/timeline"),
            headers={"Retry-After": "45"},
        ).raise_for_status()

    monkeypatch.setattr(web, "run_triage_with_details", recorded)
    monkeypatch.setattr(web, "fetch_timeline", limited)
    response = local.post(
        "/api/triage", json={"repo": "openminion/openminion", "issue": 1218, "check_prs": True}
    )
    assert set(response.json()) == {"error"}
    assert "45 seconds" in response.json()["error"]
    assert "timeline incomplete" in response.json()["error"]


def test_older_replays_point_to_latest_saved_decision_without_rewriting_history(local):
    rows = local.get("/api/recordings").json()
    older = [r for r in rows if "newer_index" in r]
    assert {r["issue"]["issue_number"] for r in older} == {1236, 1268, 1269, 1270}
    for old in older:
        latest = rows[old["newer_index"]]
        assert "newer_index" not in latest
        for key in ("repo", "issue_number"):
            assert old["issue"][key] == latest["issue"][key]
        assert old["routing"]["action"] == "Investigate"
        assert latest["routing"]["action"] == "Coordinate"


def test_older_replays_follow_instants_across_offsets(monkeypatch):
    pair = [d for d in web.demo() if d["issue"]["issue_number"] == 1236]
    pair[0]["runtime"]["fetched_at"] = "2026-12-17T09:00:00+08:00"
    pair[1]["runtime"]["fetched_at"] = "2026-12-17T02:00:00+00:00"
    monkeypatch.setattr(web, "demo", lambda: list(reversed(pair)))
    rows = web.recorded_runs()
    assert rows[0]["newer_index"] == 1
    assert rows[1]["issue"]["assignees"] and "newer_index" not in rows[1]
