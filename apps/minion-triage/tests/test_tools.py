import json

from minion_triage import tools


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def read(self):
        return json.dumps(self._payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_fetch_filters_pull_requests_and_truncates(monkeypatch):
    payload = [
        {
            "number": 7,
            "title": "Real issue",
            "labels": [{"name": "bug"}],
            "comments": 3,
            "created_at": "2026-12-01T00:00:00Z",
            "body": "x" * 900,
        },
        {
            "number": 8,
            "title": "A pull request",
            "labels": [],
            "comments": 0,
            "created_at": "2026-12-01T00:00:00Z",
            "body": "pr body",
            "pull_request": {"url": "https://api.github.com/..."},
        },
    ]
    monkeypatch.setattr(
        tools.urllib.request, "urlopen", lambda req, timeout=30: _FakeResponse(payload)
    )
    issues = tools._fetch_issues_json("owner/name", 5)
    assert [i["number"] for i in issues] == [7]
    assert issues[0]["labels"] == ["bug"]
    assert len(issues[0]["body_excerpt"]) == 400


def test_save_triage_report_writes_file(tmp_path):
    target = tmp_path / "report.md"
    # The decorated tool remains directly callable.
    result = tools.save_triage_report(str(target), "# hello\n")
    assert target.read_text(encoding="utf-8") == "# hello\n"
    assert "saved" in result
