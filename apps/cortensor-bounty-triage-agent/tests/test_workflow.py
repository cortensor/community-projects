"""Offline regressions for GitHub evidence, SDK payloads, and decision review."""
import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from openminion.services.runtime.ingress.types import RuntimeTurnResult

import agent


@pytest.mark.parametrize("state,comments,signals,expected", [
    ("open", 2, 0, ("LOW", "GO")),
    ("open", 3, 0, ("MEDIUM", "NEEDS_INFO")),
    ("open", 8, 2, ("MEDIUM", "NEEDS_INFO")),
    ("open", 9, 1, ("HIGH", "SKIP")),
    ("open", 4, 3, ("HIGH", "SKIP")),
    ("closed", 0, 0, ("LOW", "SKIP")),
])
def test_rules(state, comments, signals, expected):
    assert agent.competition_rules(state, comments, signals) == expected


def github_stub(monkeypatch, incomplete=False):
    def get(self, url, **kwargs):
        if "page=100&page=" not in url:
            result = {"title": "Example", "comments": 101, "state": "open"}
        elif url.endswith("page=1"):
            result = [{"id": i, "body": "hello"} for i in range(100)]
        else:
            result = [] if incomplete else [{"id": 100, "body": "/claim"}]
        return httpx.Response(200, json=result, request=httpx.Request("GET", url))
    monkeypatch.setattr(httpx.Client, "get", get)


def test_second_page_counts(monkeypatch):
    github_stub(monkeypatch)
    assert agent.fetch_github_issue("a/b", 1)["attempt_claim_count"] == 1


def test_incomplete_comments_stop_triage(monkeypatch):
    github_stub(monkeypatch, True)
    with pytest.raises(RuntimeError, match="incomplete"):
        agent.fetch_github_issue("a/b", 1)


def test_ignore_earlier_assistant_and_user_json():
    report = dict(repo="a/b", issue_number=1, verdict="GO", competition_level="LOW", summary="test")
    payload = {"messages": [{"role": "assistant", "text": json.dumps(report)},
                            {"role": "user", "text": json.dumps(report)}]}
    assert agent._extract_json_verdict(payload) == (None, "")


@pytest.mark.parametrize("mode,status,attempts", [
    ("valid", "verified", 1), ("fenced", "verified", 1), ("retry", "verified", 2),
    ("batch", "fallback", 2), ("failed", "fallback", 2),
    ("other_issue", "fallback", 2), ("invalid", "fallback", 2), ("conflict", "conflict", 1),
])
def test_runtime_contract(monkeypatch, tmp_path, mode, status, attempts):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(agent, "SDK_VERSION", "0.1.27+fixture")
    github_stub(monkeypatch)
    calls = []
    closed = []

    def turn(*, payload):
        calls.append(payload)
        body = json.dumps(dict(repo="a/b", issue_number=2 if mode == "other_issue" else 1,
                               verdict="GO" if mode == "conflict" else "SKIP",
                               competition_level="HIGH", summary="Example"))
        if mode == "invalid" or (mode == "retry" and len(calls) == 1):
            body = "Invalid"
        if mode == "batch":
            body = json.dumps([json.loads(body)])
        if mode == "fenced":
            body = "default: " + chr(96)*3 + "json\n" + body + "\n" + chr(96)*3
        result = RuntimeTurnResult(id="test", channel="console", target="user", body=body,
                                 metadata={"run_id": f"turn-{len(calls)}", "run_state": "completed"},
                                 agent_id="default").as_payload()
        if mode == "failed":
            result["run_state"] = "failed"
        return result

    runtime = SimpleNamespace(run_turn=turn, close=lambda: closed.append(True))
    monkeypatch.setattr(agent.APIRuntime, "from_config", lambda **kw: runtime)
    details = asyncio.run(agent.run_triage_with_details("a/b", 1))
    assert len(calls) == attempts and closed == [True]
    assert all(agent.SUMMARY_GUIDE in call["message"] for call in calls)
    if attempts == 2:
        assert calls[1]["message"] != calls[0]["message"]
        record = json.loads(calls[1]["message"].split("Record: ", 1)[1])
        assert record["comments"] == 101 and record["issue_number"] == 1
        assert record["assigned_count"] == 0 and record["attempt_claim_count"] == 1
    assert len({call["session_id"] for call in calls}) == attempts
    assert details["runtime"]["sdk"] == "openminion==0.1.27+fixture"
    assert details["runtime"]["attempts"] == attempts
    assert details["runtime"]["session_id"] == calls[-1]["session_id"]
    assert details["verification"]["status"] == status
    assert details["report"]["issue_number"] == 1
    assert details["verdict_source"].startswith("RULE" if status == "fallback" else "LLM")
    assert details["verification"]["rule_consistent"] is {
        "verified": True, "conflict": False, "fallback": None
    }[status]


@pytest.mark.parametrize("field", ["body", "output", "data", "reply"])
@pytest.mark.parametrize("size", [1, 2])
def test_single_report_never_selects_an_array_element(field, size):
    reports = [
        dict(repo="a/b", issue_number=i, verdict="GO", competition_level="LOW", summary="test")
        for i in range(1, size + 1)
    ]
    for value in (reports, json.dumps(reports), "default: " + json.dumps(reports)):
        assert agent._extract_json_verdict({field: value}) == (None, "")


def test_only_final_assistant_message_can_supply_report():
    report = dict(repo="a/b", issue_number=1, verdict="GO", competition_level="LOW", summary="test")
    last = {"role": "assistant", "text": json.dumps(report)}
    parsed, _ = agent._extract_json_verdict({"messages": [{"role": "user", "text": "hi"}, last]})
    assert parsed.issue_number == 1
    assert agent._extract_json_verdict({"messages": [last, report]}) == (None, "")
    assert agent._extract_json_verdict([report]) == (None, "")

@pytest.mark.parametrize("text,tag", [
    ("/claim this", "CLAIM"), ("hello\n/attempt 541", "ATTEMPT"),
    ("https://github.com/org/repo/pull/42", "PR/BOT"),
    ("PR #21", "PR/BOT"), ("> /claim", None), ("`/claim`", None),
    ("https://example.com/claim", None), ("/claimant", None),
    ("```text\n/attempt\n```", None),
    ("```PR #22```\n/claim", "CLAIM"),
    ("````markdown\n```text\n/claim\n```\n````", None),
    ("~~~~markdown\n~~~\n/attempt\n~~~\n~~~~~\n/claim", "CLAIM"),
    ("```markdown\n```text\nPR #21\n```\n/attempt", "ATTEMPT"),
])
def test_comment_signal(text, tag):
    assert agent.comment_signal(text) == tag


def test_quiet_does_not_mean_available():
    assert agent.competition_rules("open", 0, 0, True) == ("MEDIUM", "NEEDS_INFO")
    assert agent.competition_rules("open", 1, 1) == ("MEDIUM", "NEEDS_INFO")
    assert agent.competition_rules("closed", 1, 1, True)[1] == "SKIP"
    assert agent.competition_rules("open", 9, 0, True) == ("HIGH", "SKIP")


def test_pull_request_is_not_an_issue(monkeypatch):
    def get(self, url, **kwargs):
        return httpx.Response(200, json={"pull_request": {}}, request=httpx.Request("GET", url))
    monkeypatch.setattr(httpx.Client, "get", get)
    with pytest.raises(ValueError, match="pull request"):
        agent.fetch_github_issue("a/b", 1)


def test_comment_pointers_span_pages_without_copying_discussion(monkeypatch):
    import triage_queue as q

    def get(self, url, **kwargs):
        if "/comments?" not in url:
            data = {"title": "A", "state": "open", "comments": 101,
                    "assignees": [{"login": "Alex"}]}
        elif url.endswith("page=1"):
            data = [{"id": i, "body": "/claim"} for i in range(1, 101)]
            data[0]["author_association"] = "OWNER"
            data[3]["author_association"] = "MEMBER"
            data[4].update(author_association="CONTRIBUTOR", user={"login": "alex"}, body="private excerpt")
        else:
            data = [{"id": 101, "body": "/attempt 2"}]
        return httpx.Response(200, json=data, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.Client, "get", get)
    issue = agent.fetch_github_issue("demo/repo", 2)
    assert issue["discussion"] == {"team": 4, "assignee": 5, "latest": 101, "signal": 101}
    saved = q.compact({"issue": issue, "runtime": {}})["issue"]
    assert "excerpt" not in json.dumps(saved) and "competing_samples" not in saved
    links = q.discussion_links(saved, "https://github.com/demo/repo/issues/2")
    assert len(links) == 3
    assert links[0]["url"].endswith("#issuecomment-4")
    assert links[0]["label"] == "Repository team comment"
    assert links[1]["url"].endswith("#issuecomment-5")
    assert links[2]["url"].endswith("#issuecomment-101")
    assert links[2]["label"] == "Competition signal / Latest comment"
