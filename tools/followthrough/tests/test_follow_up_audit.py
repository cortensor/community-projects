"""scripts/follow_up_audit.py: FOLLOW_UP_DUE items re-checked against a synthetic GitHub timeline (no network)."""

import collections
import email.message
import importlib.util
import io
import json
import urllib.error
from pathlib import Path

import pytest

from followthrough import config
from followthrough.github import GitHub

ROOT = Path(__file__).resolve().parents[1]
AS_OF = "2026-12-16T00:00:00Z"
AUTHOR = "contrib"
NONE = dict.fromkeys(("due", "replied", "replied_in_pr", "merged", "early", "no_request", "error"), 0)


def _script():
    spec = importlib.util.spec_from_file_location("follow_up_audit", ROOT / "scripts/follow_up_audit.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _comment(login, assoc, when):
    return {"event": "commented", "user": {"login": login}, "author_association": assoc, "created_at": when}


def _review(login, assoc, when, state):
    return {"event": "reviewed", "user": {"login": login}, "author_association": assoc, "submitted_at": when,
            "state": state}


def _commit(when):
    return {"event": "committed", "author": {"name": "x", "date": when}}


class FakeClient:
    """Stands in for GitHub: issue() and timeline() from dicts, every call recorded."""

    def __init__(self, timelines, is_pr=()):
        self.timelines = timelines
        self.is_pr = set(is_pr)
        self.calls = []

    def issue(self, owner, repo, number):
        self.calls.append(("issue", number))
        item = {"number": number, "user": {"login": AUTHOR}, "author_association": "CONTRIBUTOR",
                "created_at": "2026-11-01T00:00:00Z"}
        if number in self.is_pr:
            item["pull_request"] = {}
        return item

    def timeline(self, owner, repo, number):
        self.calls.append(("timeline", number))
        return self.timelines[number]


def _digest(numbers, source="label"):
    items = [{"number": n, "action": "FOLLOW_UP_DUE", "source": source, "dates": {"requested_on": "2026-12-01"}}
             for n in numbers]
    items.append({"number": 999, "action": "NO_ACTION", "source": "reading", "dates": {}})
    return {"repo": "o/r", "as_of": AS_OF, "items": items}


TIMELINES = {
    1: [_comment(AUTHOR, "CONTRIBUTOR", "2026-11-20T00:00:00Z"), _comment("lead", "MEMBER", "2026-12-01T09:00:00Z")],
    2: [_comment("lead", "MEMBER", "2026-12-01T00:00:00Z"), _comment(AUTHOR, "CONTRIBUTOR", "2026-12-02T00:00:00Z")],
    3: [_comment("lead", "OWNER", "2026-12-12T00:00:00Z")],
    4: [_comment("passer-by", "NONE", "2026-12-01T00:00:00Z")],
}


def test_four_verdicts_from_synthetic_timelines():
    audit = _script().audit(_digest([1, 2, 3, 4]), FakeClient(TIMELINES), config.load("policy"), config.load("ops"))
    assert audit["verdicts"] == {**NONE, "due": 1, "replied": 1, "early": 1, "no_request": 1}
    assert audit["audited"] == 4 and audit["follow_up_due_in_digest"] == 4
    assert audit["by_source"] == {"label": {**NONE, "due": 1, "replied": 1, "early": 1, "no_request": 1}}
    assert audit["requested_on_matches"] == 1  # due threads only: thread 1 asked on the digest's requested_on


def test_events_after_as_of_are_ignored():
    late_reply = [_comment("lead", "MEMBER", "2026-12-01T00:00:00Z"), _comment(AUTHOR, "NONE", "2026-12-17T00:00:00Z")]
    late_request = [_comment("lead", "MEMBER", "2026-12-20T00:00:00Z")]
    audit = _script().audit(_digest([1, 2]), FakeClient({1: late_reply, 2: late_request}),
                            config.load("policy"), config.load("ops"))
    assert audit["verdicts"]["due"] == 1 and audit["verdicts"]["no_request"] == 1


def _ts(text):
    return _script().parse_ts(text)


def test_due_exactly_at_follow_up_days_and_early_one_second_before():
    verdict = _script().verdict
    request = [(_ts("2026-12-09T00:00:00Z"), "maintainer")]
    assert verdict(request, _ts("2026-12-16T00:00:00Z"), 7) == ("due", request[0][0])
    assert verdict(request, _ts("2026-12-15T23:59:59Z"), 7) == ("early", request[0][0])
    late = [(_ts("2026-12-09T00:00:01Z"), "maintainer")]
    assert verdict(late, _ts("2026-12-16T00:00:00Z"), 7)[0] == "early"


def test_reply_must_come_after_the_request_not_at_the_same_instant():
    verdict = _script().verdict
    asked = _ts("2026-12-09T00:00:00Z")
    as_of = _ts("2026-12-16T00:00:00Z")
    assert verdict([(asked, "maintainer"), (asked, "contributor")], as_of, 7)[0] == "due"
    later = _ts("2026-12-09T00:00:01Z")
    assert verdict([(asked, "maintainer"), (later, "contributor")], as_of, 7)[0] == "replied"


def test_events_exactly_at_as_of_count():
    verdict = _script().verdict
    as_of = _ts("2026-12-16T00:00:00Z")
    events = [(_ts("2026-12-01T00:00:00Z"), "maintainer"), (as_of, "contributor")]
    assert verdict(events, as_of, 7)[0] == "replied"


def test_window_and_associations_come_from_config():
    policy, ops = config.load("policy"), config.load("ops")
    module = _script()
    thread3 = {3: TIMELINES[3]}  # request 4 days before as_of
    short = {**policy, "windows": {**policy["windows"], "follow_up_days": 3}}
    assert module.audit(_digest([3]), FakeClient(thread3), short, ops)["verdicts"]["due"] == 1
    assert module.audit(_digest([3]), FakeClient(thread3), policy, ops)["verdicts"]["early"] == 1
    owners_only = {**ops, "audit": {**ops["audit"], "maintainer_associations": ["OWNER"]}}
    assert module.audit(_digest([1]), FakeClient(TIMELINES), policy, owners_only)["verdicts"]["no_request"] == 1
    one = {**ops, "audit": {**ops["audit"], "max_threads": 1}}
    capped = module.audit(_digest([1, 2, 3]), FakeClient(TIMELINES), policy, one)
    assert capped["audited"] == 1 and capped["not_audited"] == 2


def test_reviews_and_commits():
    policy, ops = config.load("policy"), config.load("ops")
    timelines = {
        5: [_review("lead", "MEMBER", "2026-12-01T00:00:00Z", "changes_requested")],
        6: [_review("lead", "MEMBER", "2026-12-01T00:00:00Z", "approved")],
        7: [_review("lead", "MEMBER", "2026-12-01T00:00:00Z", "changes_requested"), _commit("2026-12-03T00:00:00Z")],
    }
    audit = _script().audit(_digest([5, 6, 7]), FakeClient(timelines, is_pr={5, 6, 7}), policy, ops)
    assert audit["verdicts"] == {**NONE, "due": 1, "replied": 1, "no_request": 1}


def test_output_is_counts_only_and_detail_is_separate():
    module = _script()
    audit = module.audit(_digest([1, 2]), FakeClient(TIMELINES), config.load("policy"), config.load("ops"))
    text = json.dumps(module.public(audit))
    assert "contrib" not in text and "lead" not in text and '"number"' not in text
    assert [row["number"] for row in audit["_detail"]] == [1, 2]
    assert "_detail" not in module.public(audit)


def test_detail_file_must_stay_out_of_git(tmp_path):
    module = _script()
    module.check_detail_path(tmp_path / "audit.json", config.load("policy"))
    module.check_detail_path(ROOT / "out" / "audit.json", config.load("policy"))
    with pytest.raises(SystemExit):
        module.check_detail_path(ROOT / "docs" / "audit.json", config.load("policy"))


def test_only_get_requests_reach_github(tmp_path):
    calls = []

    def opener(req, timeout=None):
        calls.append(req.get_method())
        raise urllib.error.HTTPError(req.full_url, 404, "not found", email.message.Message(), io.BytesIO(b""))

    gh = GitHub(config.load("policy"), env={}, opener=opener, root=tmp_path)
    audit = _script().audit(_digest([1]), gh, config.load("policy"), config.load("ops"))
    assert audit["verdicts"]["error"] == 1 and set(calls) == {"GET"}


def test_script_has_no_write_call():
    source = (ROOT / "scripts/follow_up_audit.py").read_text(encoding="utf-8")
    for word in ("POST", "PATCH", "PUT", "DELETE", ".post(", "post_comment"):
        assert word not in source


# -- pull requests linked to the issue (ADR 0026, through followthrough.pr_activity) ----------------------------

def _linked(pr, opened, merged_at=None, closed_at=None):
    """Issue timeline event: pull request `pr` of the same repository cross-references the issue."""
    source = {"number": pr, "pull_request": {"merged_at": merged_at}, "created_at": opened, "closed_at": closed_at,
              "user": {"login": AUTHOR}, "author_association": "CONTRIBUTOR", "repository": {"full_name": "o/r"}}
    return {"event": "cross-referenced", "created_at": opened, "source": {"issue": source}}


def _pushed(when):
    return {"event": "committed", "committer": {"date": when}, "author": {"date": when}}


ASKED = _comment("lead", "MEMBER", "2026-12-01T00:00:00Z")


def test_an_answer_in_a_linked_pull_request_is_a_reply():
    timelines = {1: [ASKED, _linked(20, "2026-12-02T00:00:00Z")], 20: [_pushed("2026-12-03T00:00:00Z")]}
    audit = _script().audit(_digest([1]), FakeClient(timelines), config.load("policy"), config.load("ops"))
    assert audit["verdicts"] == {**NONE, "replied_in_pr": 1}
    assert audit["changed_by_pull_requests"] == 1
    assert audit["_detail"][0]["issue_only"] == "due" and audit["_detail"][0]["prs"] == [20]


def test_a_maintainer_review_in_the_pull_request_restarts_the_window():
    review = _review("lead", "MEMBER", "2026-12-12T00:00:00Z", "changes_requested")
    timelines = {1: [ASKED, _linked(20, "2026-12-02T00:00:00Z")], 20: [_pushed("2026-12-03T00:00:00Z"), review]}
    audit = _script().audit(_digest([1]), FakeClient(timelines), config.load("policy"), config.load("ops"))
    assert audit["verdicts"] == {**NONE, "early": 1}


def test_merged_after_the_request_with_nothing_open_is_not_due():
    merged = _linked(20, "2026-11-25T00:00:00Z", merged_at="2026-12-05T00:00:00Z", closed_at="2026-12-05T00:00:00Z")
    timelines = {1: [ASKED, merged], 20: []}
    audit = _script().audit(_digest([1]), FakeClient(timelines), config.load("policy"), config.load("ops"))
    assert audit["verdicts"] == {**NONE, "merged": 1}


def test_a_closed_pull_request_does_not_count_and_the_future_is_ignored():
    closed = _linked(20, "2026-12-02T00:00:00Z", closed_at="2026-12-04T00:00:00Z")
    late = _linked(21, "2026-12-20T00:00:00Z")
    timelines = {1: [ASKED, closed, late], 20: [_pushed("2026-12-03T00:00:00Z")], 21: [_pushed("2026-12-20T00:00:00Z")]}
    audit = _script().audit(_digest([1]), FakeClient(timelines), config.load("policy"), config.load("ops"))
    assert audit["verdicts"] == {**NONE, "due": 1} and audit["changed_by_pull_requests"] == 0


def test_an_open_pull_request_in_the_snapshot_naming_the_issue_is_linked():
    snapshot = {"threads": [{"number": 30, "is_pr": True, "title": "Fix it", "body": "Closes #1", "comments": [],
                             "created_at": "2026-12-02T00:00:00Z", "author": {"login": AUTHOR, "maintainer": False}}]}
    timelines = {1: [ASKED], 30: [_pushed("2026-12-04T00:00:00Z")]}
    module = _script()
    assert module.audit(_digest([1]), FakeClient(timelines), config.load("policy"), config.load("ops"))[
        "verdicts"]["due"] == 1
    audit = module.audit(_digest([1]), FakeClient(timelines), config.load("policy"), config.load("ops"), snapshot)
    assert audit["verdicts"] == {**NONE, "replied_in_pr": 1}


# The 29 FOLLOW_UP_DUE threads of the 16 December 2026 live sweep, from the fixture the sweep's own rule is tested on
# (numbers, roles and times only). Hand check (tests/test_pr_activity.py EXPECTED): 7 are a real follow-up; #567's
# maintainer accepts the work for later on its pull request, which a timeline cannot show.
DUE_BY_HAND = {740, 754, 856, 901, 902, 1002, 1035}
HELD = {567}


def test_the_29_follow_up_due_threads_of_16_december():
    module = _script()
    doc = json.loads((ROOT / "fixtures/follow-up-2026-12-16.json").read_text(encoding="utf-8"))
    as_of = module.parse_ts(doc["as_of"])
    threads = [t for t in doc["threads"] if t["first"]["action"] == "FOLLOW_UP_DUE"]
    assert len(threads) == 29
    got, issue_only = {}, {}
    for t in threads:
        posts = [(module.parse_ts(p["at"]), "maintainer" if p["maintainer"] else "contributor") for p in t["posts"]]
        activity = t["pr_activity"]
        got[t["number"]] = module.verdict(posts + module.pr_events(activity), as_of, 7, activity["prs"])[0]
        issue_only[t["number"]] = module.verdict(posts, as_of, 7)[0]
    assert {n for n, v in got.items() if v == "due"} == DUE_BY_HAND | HELD
    assert sum(v == "due" for v in issue_only.values()) == 27  # the old audit's reading, issue only
    counts = collections.Counter(got.values())
    assert counts == {"due": 8, "replied_in_pr": 14, "early": 7}
    assert sum(got[n] != issue_only[n] for n in got) == 19
