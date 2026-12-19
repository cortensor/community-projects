"""Compare CLI output with replay using real SDK payloads and fixed replies."""

import json
import sys
from types import SimpleNamespace

import pytest
from openminion.services.runtime.ingress.types import RuntimeTurnResult

import agent
from replay import replay

COMPLETE = {"run_state": "completed", "run_id": "sdk-run"}
REPORT = json.dumps(
    dict(
        repo="demo/repo",
        issue_number=8,
        verdict="GO",
        competition_level="LOW",
        summary="Reproduce first.",
    )
)


@pytest.mark.parametrize(
    "metadata,reply,expected",
    [
        (COMPLETE, REPORT, 0),
        (COMPLETE, REPORT.replace("8", '"8"'), 2),
        (COMPLETE, REPORT.replace("8", "8.0"), 2),
        (COMPLETE, REPORT.replace("Reproduce first.", "   "), 2),
        (
            COMPLETE,
            json.dumps({**json.loads(REPORT), "reports": [{"verdict": "SKIP"}]}),
            2,
        ),
        ({}, REPORT, 2),
        ({"run_state": "completed"}, REPORT, 2),
        ({"run_id": "sdk-run"}, REPORT, 2),
        ({"run_state": "completed", "run_id": "   "}, REPORT, 2),
        (COMPLETE, '{"verdict":"SKIP",' + REPORT[1:], 2),
        (COMPLETE, "Please restate the task conditions.", 2),
    ],
)
def test_cli_and_replay_agree(monkeypatch, tmp_path, capsys, metadata, reply, expected):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["agent.py", "--repo", "demo/repo", "--issue", "8", "--details"]
    )
    issue = dict(title="Example", state="open", comments=0)
    response = SimpleNamespace(
        status_code=200, raise_for_status=lambda: None, json=lambda: issue
    )
    monkeypatch.setattr(agent.httpx.Client, "get", lambda *args, **kwargs: response)

    def turn(*, payload):
        print("console noise during turn")
        return RuntimeTurnResult(
            id="message-only",
            channel="console",
            target="user",
            body=reply,
            metadata=metadata,
            agent_id="default",
        ).as_payload()

    runtime = SimpleNamespace(run_turn=turn, close=lambda: None)
    monkeypatch.setattr(agent.APIRuntime, "from_config", lambda **kwargs: runtime)
    if expected:
        with pytest.raises(SystemExit) as error:
            agent.main()
        assert error.value.code == expected
    else:
        agent.main()
    output = capsys.readouterr()
    assert "console noise" in output.err
    result = json.loads(output.out)
    if expected:
        assert result["verification"]["status"] == "fallback"
        assert result["runtime"]["attempts"] == 2
        with pytest.raises(ValueError):
            replay(result)
    else:
        assert result["verification"]["status"] == "verified"
        assert replay(result).verdict == "GO"


def test_replay_rejects_ambiguous_raw_response_even_if_last_value_matches():
    from triage_queue import ROOT

    record = json.loads((ROOT / "issue-1236.json").read_text(encoding="utf8"))
    record["raw_llm_reply"] = record["raw_llm_reply"].replace(
        "{", '{"issue_number":42,', 1
    )
    with pytest.raises(ValueError, match="assistant reply"):
        replay(record)


def test_boolean_is_not_issue_one():
    reply = json.dumps({**json.loads(REPORT), "issue_number": True})
    assert agent._extract_json_verdict(reply) == (None, "")


@pytest.mark.parametrize("field", ["issue", "report"])
def test_replay_checks_identity_type_even_when_values_compare_equal(field):
    from triage_queue import ROOT

    record = json.loads((ROOT / "issue-1236.json").read_text(encoding="utf8"))
    record[field]["issue_number"] = 1236.0
    with pytest.raises(ValueError):
        replay(record)


def test_provider_failure_is_not_a_verdict(monkeypatch, capsys):
    import web

    async def blocked(*args, **kwargs):
        raise agent.ProviderError("upstream detail", code="RATE_LIMITED")

    monkeypatch.setattr(agent, "run_triage_with_details", blocked)
    monkeypatch.setattr(
        sys, "argv", ["agent.py", "--repo", "demo/repo", "--issue", "8"]
    )
    with pytest.raises(SystemExit) as exit_info:
        agent.main()
    assert exit_info.value.code == 2
    error = json.loads(capsys.readouterr().out)
    assert set(error) == {"error", "reason"}
    assert "quota" in error["reason"] and "upstream detail" not in error["reason"]
    monkeypatch.setattr(web, "run_triage_with_details", blocked)
    monkeypatch.setattr(web, "JOBS", {"fixture": {"logs": []}})
    web._run_job("fixture", "demo/repo", 8)
    assert web.JOBS["fixture"]["error"] == error["reason"]


def test_unavailable_issue_returns_guidance_without_a_verdict(monkeypatch, capsys):
    import httpx

    def missing(self, url, **kwargs):
        return httpx.Response(404, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.Client, "get", missing)
    monkeypatch.setattr(
        sys, "argv", ["agent.py", "--repo", "demo/repo", "--issue", "8"]
    )
    with pytest.raises(SystemExit) as exc:
        agent.main()
    assert exc.value.code == 2
    body = json.loads(capsys.readouterr().out)
    assert set(body) == {"error", "reason"}
    assert "public visibility" in body["reason"]


def test_github_quota_has_the_same_recovery_time_in_cli_and_dashboard(monkeypatch, capsys):
    import httpx
    import web

    def blocked(self, url, **kwargs):
        return httpx.Response(
            403,
            request=httpx.Request("GET", url),
            headers={"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1800000000"},
        )

    monkeypatch.setattr(httpx.Client, "get", blocked)
    monkeypatch.setattr(sys, "argv", ["agent.py", "--repo", "demo/repo", "--issue", "8"])
    with pytest.raises(SystemExit) as exc:
        agent.main()
    assert exc.value.code == 2
    body = json.loads(capsys.readouterr().out)
    assert set(body) == {"error", "reason"}
    assert "2027-01-15T08:00:00+00:00" in body["reason"]
    monkeypatch.setattr(web, "JOBS", {"fixture": {"logs": []}})
    web._run_job("fixture", "demo/repo", 8)
    assert web.JOBS["fixture"]["error"] == body["reason"]


def test_growing_comment_page_stops_before_inference(monkeypatch, capsys):
    import httpx

    def growing(self, url, **kwargs):
        request = httpx.Request("GET", url)
        if "/comments?" not in url:
            return httpx.Response(200, request=request, json={
                "title": "Busy issue", "state": "open", "comments": 100,
            })
        assert url.endswith("page=1")
        return httpx.Response(
            200, request=request, json=[{"id": i} for i in range(100)],
            headers={"Link": f'<{url[:-1]}2>; rel="next"'},
        )

    def unexpected_model():
        pytest.fail("Incomplete GitHub evidence reached inference")

    monkeypatch.setattr(httpx.Client, "get", growing)
    monkeypatch.setattr(agent, "create_triage_agent", unexpected_model)
    monkeypatch.setattr(sys, "argv", ["agent.py", "--repo", "demo/repo", "--issue", "8"])
    with pytest.raises(SystemExit) as exc:
        agent.main()
    assert exc.value.code == 2
    body = json.loads(capsys.readouterr().out)
    assert set(body) == {"error", "reason"}
    assert body["error"] == "GitHubSnapshotError" and "Retry" in body["reason"]


@pytest.mark.parametrize("failure,expected", [
    ("timeout", "timed out"),
    ("forbidden", "403"),
    ("moved", "current issue URL"),
    ("comments", "JSON"),
])
def test_failed_github_read_returns_actionable_json(monkeypatch, capsys, failure, expected):
    import httpx

    def get(self, url, **kwargs):
        request = httpx.Request("GET", url)
        if failure == "timeout":
            raise httpx.ReadTimeout("hidden detail", request=request)
        if failure == "comments" and "/comments?" not in url:
            return httpx.Response(200, request=request, json={"state": "open", "comments": 1})
        code = {"forbidden": 403, "moved": 301, "comments": 200}[failure]
        return httpx.Response(code, request=request, text="hidden detail")

    monkeypatch.setattr(httpx.Client, "get", get)
    monkeypatch.setattr(sys, "argv", ["agent.py", "--repo", "demo/repo", "--issue", "8"])
    with pytest.raises(SystemExit) as exc:
        agent.main()
    assert exc.value.code == 2
    body = json.loads(capsys.readouterr().out)
    assert set(body) == {"error", "reason"}
    assert body["error"] == "GitHubSnapshotError" and expected in body["reason"]
    assert "hidden detail" not in body["reason"] and "rate limit" not in body["reason"]


def test_turn_timeout_is_manual_review_without_a_model_verdict(monkeypatch, capsys, tmp_path):
    import asyncio
    import triage_queue as q
    import web

    async def timeout(*args, **kwargs):
        raise agent.TurnTimeoutError("private session detail")

    for module in (agent, web, q):
        monkeypatch.setattr(module, "run_triage_with_details", timeout)
    monkeypatch.setattr(sys, "argv", ["agent.py", "--repo", "demo/repo", "--issue", "555"])
    with pytest.raises(SystemExit) as exc:
        agent.main()
    assert exc.value.code == 2
    body = json.loads(capsys.readouterr().out)
    assert body == {"error": "TurnTimeoutError", "reason": agent.TURN_TIMEOUT_NOTICE}
    monkeypatch.setattr(web, "JOBS", {"test": {"logs": [], "result": None}})
    web._run_job("test", "demo/repo", 555)
    assert web.JOBS["test"]["error"] == body["reason"]
    assert web.JOBS["test"]["result"] is None
    rows, errors = asyncio.run(q.collect("demo/repo", [555], tmp_path / "run"))
    assert rows == [] and errors[0]["reason"] == body["reason"]
    assert not list((tmp_path / "run").glob("*.json"))
