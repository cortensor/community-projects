"""scripts/check_results.py: rows of a frozen result checked against recorded GitHub records (no network)."""

import copy
import email.message
import importlib.util
import io
import json
from pathlib import Path

from followthrough import config
from followthrough.github import GitHub, GitHubError

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = json.loads((ROOT / "fixtures/check-results-2026-12-17.json").read_text(encoding="utf-8"))
POLICY, OPS = config.load("policy"), config.load("ops")


def _script():
    spec = importlib.util.spec_from_file_location("check_results", ROOT / "scripts/check_results.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeClient:
    """Stands in for GitHub: every endpoint the script reads, from the fixture; every call recorded."""

    def __init__(self, threads):
        self.threads = threads
        self.calls = []

    def _part(self, name, number):
        self.calls.append((name, number))
        if self.threads[str(number)] == "deleted":
            err = GitHubError("GitHub returned HTTP 404")
            err.status = 404
            raise err
        return self.threads[str(number)].get(name, [])

    def issue(self, owner, repo, number):
        return self._part("issue", number)

    def comments(self, owner, repo, number):
        return self._part("comments", number)

    def reviews(self, owner, repo, number):
        return self._part("reviews", number)

    def review_comments(self, owner, repo, number):
        return self._part("review_comments", number)

    def pull_commits(self, owner, repo, number):
        return self._part("commits", number)


def _run(threads=None, results=None):
    client = FakeClient(threads or copy.deepcopy(FIXTURE["threads"]))
    rows = _script().check(results or FIXTURE["results"], client, POLICY, OPS)
    return {r["number"]: r for r in rows}, client


def test_every_action_row_matches_and_no_action_is_skipped():
    rows, client = _run()
    assert sorted(rows) == [10, 20, 30]
    assert all(r["match"] for r in rows.values())
    assert rows[10]["last_role"] == "maintainer" and rows[10]["last_date"] == "2026-12-03"
    assert rows[20]["last_role"] == "contributor" and rows[20]["linked_prs"] == [21]
    assert 40 not in {n for _, n in client.calls}


def test_a_changed_last_actor_is_reported_and_exits_non_zero():
    threads = copy.deepcopy(FIXTURE["threads"])
    threads["21"]["comments"].append(
        {"created_at": "2026-12-05T07:00:00Z", "user": {"login": "maintainer-a"}, "author_association": "OWNER"})
    rows, _ = _run(threads)
    assert not rows[20]["match"] and not rows[20]["role_ok"] and rows[20]["last_role"] == "maintainer"
    assert rows[20]["result"] == "mismatch"
    summary = _script().summary(list(rows.values()), FIXTURE["results"], [], _now())
    assert (summary["match"], summary["mismatch"], summary["checked"]) == (2, 1, 3)


def test_a_deleted_thread_is_gone_not_a_match():
    threads = copy.deepcopy(FIXTURE["threads"])
    threads["30"] = "deleted"
    rows, _ = _run(threads)
    assert rows[30]["result"] == "gone" and not rows[30]["match"]
    summary = _script().summary(list(rows.values()), FIXTURE["results"], [], _now())
    assert (summary["match"], summary["gone"], summary["mismatch"]) == (2, 1, 0)


def test_bot_events_are_dropped():
    rows, _ = _run()
    assert rows[10]["match"]  # the [bot] comment of 10 Dec would otherwise be the last, contributor-side event
    threads = copy.deepcopy(FIXTURE["threads"])
    threads["10"]["comments"][1]["user"]["login"] = "helper"
    rows, _ = _run(threads)
    assert not rows[10]["match"] and rows[10]["last_date"] == "2026-12-10"


def test_events_after_as_of_are_dropped():
    rows, _ = _run()
    assert rows[10]["last_date"] == "2026-12-03"  # the contributor reply at 19:00 on as_of's day comes after as_of
    results = copy.deepcopy(FIXTURE["results"])
    results["as_of"] = "2026-12-17T20:00:00Z"
    rows, _ = _run(results=results)
    assert not rows[10]["match"] and rows[10]["last_role"] == "contributor"


def test_age_below_the_window_does_not_match():
    results = copy.deepcopy(FIXTURE["results"])
    results["as_of"] = "2026-12-08T00:00:00Z"
    rows, _ = _run(results=results)
    assert rows[10]["age_days"] == 5 and not rows[10]["age_ok"] and not rows[10]["match"]


def test_output_names_no_person():
    rows, _ = _run()
    text = json.dumps(list(rows.values())) + "\n".join(_script().line(r) for r in rows.values())
    for login in ("maintainer-a", "maintainer-b", "contributor-a", "contributor-b", "helper"):
        assert login not in text
    assert not {"login", "user", "author"} & {k for r in rows.values() for k in r}


def _now():
    from datetime import UTC, datetime
    return datetime(2026, 12, 18, tzinfo=UTC)


class _Resp(io.BytesIO):
    status = 200

    def __init__(self):
        super().__init__(b"[]")
        self.headers = email.message.Message()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_client_reads_the_pull_request_endpoints_with_get(tmp_path):
    seen = []

    def opener(req, timeout):
        seen.append((req.get_method(), req.full_url.split("?")[0].rsplit("/", 2)[-2:]))
        return _Resp()

    gh = GitHub(POLICY, env={}, opener=opener, root=tmp_path)
    gh.reviews("o", "r", 5), gh.review_comments("o", "r", 5), gh.pull_commits("o", "r", 5)
    assert seen == [("GET", ["5", "reviews"]), ("GET", ["5", "comments"]), ("GET", ["5", "commits"])]


def test_client_error_carries_the_http_status(tmp_path):
    import urllib.error

    def opener(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 404, "Not Found", email.message.Message(), None)

    gh = GitHub(POLICY, env={}, opener=opener, root=tmp_path)
    try:
        gh.issue("o", "r", 5)
    except GitHubError as err:
        assert err.status == 404
    else:
        raise AssertionError("no error")
