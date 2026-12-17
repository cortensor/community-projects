from __future__ import annotations

import json

import pytest

from reprominion.github_issue import (
    IssueFetchError,
    cache_issue,
    fetch_issue,
    load_cached_issue,
    normalize_issue,
    parse_issue_ref,
)


def test_parse_url():
    ref = parse_issue_ref("https://github.com/openminion/openminion/issues/1219")
    assert ref.repo == "openminion/openminion"
    assert ref.number == 1219
    assert ref.url.endswith("/issues/1219")


def test_parse_url_with_trailing_slash_and_query():
    ref = parse_issue_ref("https://github.com/acme/widget/issues/7/?foo=bar")
    assert (ref.repo, ref.number) == ("acme/widget", 7)


def test_parse_short_form():
    ref = parse_issue_ref("other/repo#42")
    assert (ref.repo, ref.number) == ("other/repo", 42)
    assert ref.url == "https://github.com/other/repo/issues/42"


def test_parse_hash_and_bare_number_use_default_repo():
    assert parse_issue_ref("#12").number == 12
    ref = parse_issue_ref("34", default_repo="acme/widget")
    assert (ref.repo, ref.number) == ("acme/widget", 34)


@pytest.mark.parametrize("text", ["", "not-an-issue", "https://example.com/x/1", "#", "openminion/openminion#x"])
def test_parse_rejects_garbage(text):
    with pytest.raises(ValueError):
        parse_issue_ref(text)


def _payload(**overrides):
    base = {
        "number": 5,
        "title": "Something is broken",
        "state": "open",
        "html_url": "https://github.com/a/b/issues/5",
        "body": "details",
        "labels": [{"name": "bug"}, {"name": "sdk"}],
        "user": {"login": "alice"},
        "repository_url": "https://api.github.com/repos/a/b",
        "created_at": "2026-01-01T00:00:00Z",
    }
    base.update(overrides)
    return base


def test_normalize_issue():
    issue = normalize_issue(_payload())
    assert issue["repo"] == "a/b"
    assert issue["number"] == 5
    assert issue["labels"] == ["bug", "sdk"]
    assert issue["author"] == "alice"
    assert issue["body"] == "details"


def test_normalize_rejects_pull_request():
    with pytest.raises(IssueFetchError):
        normalize_issue(_payload(pull_request={"url": "x"}))


class _FakeResponse:
    def __init__(self, payload):
        self._data = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_fetch_issue_uses_rest_and_token(monkeypatch):
    seen = {}

    def fake_urlopen(request, timeout=None):
        seen["url"] = request.full_url
        seen["headers"] = {k.lower(): v for k, v in request.header_items()}
        return _FakeResponse(_payload())

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    issue = fetch_issue("a/b", 5, token="secret-token")
    assert seen["url"] == "https://api.github.com/repos/a/b/issues/5"
    assert seen["headers"]["authorization"] == "Bearer secret-token"
    assert issue["title"] == "Something is broken"


def test_cache_roundtrip(tmp_path):
    path = tmp_path / "issue.json"
    issue = normalize_issue(_payload())
    cache_issue(issue, path)
    loaded = load_cached_issue(path)
    assert loaded == issue
    assert load_cached_issue(tmp_path / "missing.json") is None
    path.write_text("not json", encoding="utf-8")
    assert load_cached_issue(path) is None
