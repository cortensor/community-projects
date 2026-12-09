import json

from smokejack.upstream import UpstreamSearch, clean_query


class FakeGitHub:
    def __init__(self, items=None, status=200, headers=None):
        self.items = items if items is not None else []
        self.status = status
        self.headers = headers or {"X-RateLimit-Remaining": "9"}
        self.urls = []

    def __call__(self, url, headers):
        self.urls.append(url)
        return self.status, self.headers, json.dumps({"items": self.items})


ISSUE = {"number": 248, "title": "Tools hidden", "state": "open", "html_url": "https://github.com/o/r/issues/248",
         "updated_at": "2026-10-13T00:00:00Z"}
PR = {"number": 250, "title": "Expose @tool", "state": "closed", "html_url": "https://github.com/o/r/pull/250",
      "updated_at": "2026-10-13T00:00:00Z", "pull_request": {"merged_at": "2026-10-13T01:00:00Z"}}


def make(tmp_path, fetch, now=lambda: 1000.0, **kw):
    return UpstreamSearch("o/r", cache_dir=tmp_path / "cache", fetch=fetch, now=now, **kw)


def test_results_cover_issues_and_prs(tmp_path):
    gh = FakeGitHub([ISSUE, PR])
    out = make(tmp_path, gh).search("tool hidden profile_inactive")
    assert [(r["kind"], r["number"], r["state"]) for r in out.results] == [("issue", 248, "open"), ("pr", 250, "merged")]
    assert "repo%3Ao%2Fr" in gh.urls[0]
    assert "is%3A" not in gh.urls[0]  # no is:issue filter, so PRs are included


def test_second_search_is_served_from_disk(tmp_path):
    gh = FakeGitHub([ISSUE])
    s = make(tmp_path, gh)
    assert not s.search("same words").cached
    again = s.search("same words")
    assert again.cached and again.results[0]["number"] == 248
    assert len(gh.urls) == 1
    # a new object with the same cache dir also hits the cache
    assert make(tmp_path, FakeGitHub()).search("same words").cached


def test_cache_expires(tmp_path):
    gh = FakeGitHub([ISSUE])
    t = {"now": 1000.0}
    s = make(tmp_path, gh, now=lambda: t["now"], ttl_s=60)
    s.search("q words")
    t["now"] += 120
    assert not s.search("q words").cached
    assert len(gh.urls) == 2


def test_rate_limit_stops_further_calls_and_falls_back_to_stale(tmp_path):
    t = {"now": 1000.0}
    ok = make(tmp_path, FakeGitHub([ISSUE]), now=lambda: t["now"], ttl_s=10)
    ok.search("known words")
    t["now"] += 100  # cache is now stale
    limited = FakeGitHub(status=403, headers={"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(int(t["now"]) + 600)})
    s = make(tmp_path, limited, now=lambda: t["now"], ttl_s=10)
    first = s.search("known words")
    assert "rate limit" in first.note and first.results[0]["number"] == 248  # stale answer, flagged
    other = s.search("different words")
    assert "rate limit" in other.note and other.results == []
    assert len(limited.urls) == 1  # the second query did not hit the network


def test_network_error_does_not_raise(tmp_path):
    def boom(url, headers):
        raise OSError("down")

    out = make(tmp_path, boom).search("anything here")
    assert out.results == [] and "network error" in out.note


def test_query_cleaning_blocks_qualifiers_and_redacts(tmp_path):
    assert clean_query("repo:evil/x is:closed tool_schema_count zero") == "tool_schema_count zero"
    assert len(clean_query("a " * 400)) <= 200
    gh = FakeGitHub([])
    s = make(tmp_path, gh, redact=lambda t: t.replace("SECRETVALUE", "<x>"))
    s.search("failure with SECRETVALUE inside")
    assert "SECRETVALUE" not in gh.urls[0]
    assert s.search("   ").note == "empty query"
