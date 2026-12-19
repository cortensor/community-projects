"""Linked pull requests and who acted last (ADR 0026): the rule, the collector, the sweep and the digest line."""

from __future__ import annotations

import copy
import importlib.util
import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from followthrough import config, digest, pr_activity, rules
from followthrough.agents import ReadOutcome, ReadReport
from followthrough.sweep import decide_all, with_pr_activity

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures/follow-up-2026-12-16.json"
_SPEC = importlib.util.spec_from_file_location("follow_up_fixture", ROOT / "scripts/follow_up_fixture.py")
assert _SPEC and _SPEC.loader
BUILDER = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(BUILDER)
NOW = datetime(2026, 12, 16, 6, 22, 48, tzinfo=UTC)

# Hand-checked answers for the 55 threads the 16 December 2026 sweep put in a waiting action (each thread and its
# pull requests read on GitHub as of 06:22:48 UTC). #567 is left out: its maintainer's last word on the pull request
# accepts the work for later, which only a reading of that message shows.
EXPECTED = {
    rules.FOLLOW_UP_DUE: [740, 754, 856, 901, 902, 1002, 1035],
    rules.TAKEOVER_ALLOWED: [811],
    rules.MAINTAINER_REPLY_PENDING: [480, 616, 635, 641, 674, 676, 720, 726, 727, 777, 778, 870, 926, 927, 928, 940,
                                     1020],
    rules.NO_ACTION: [454, 603, 618, 634, 640, 642, 648, 652, 653, 655, 724, 725, 733, 759, 770, 806, 854, 883, 932,
                      937, 943, 952, 954, 999, 1007, 1016, 1025, 1038, 1042],
}
LEFT_FOR_READING = {567}


@pytest.fixture(scope="module")
def policy() -> dict[str, Any]:
    return config.load("policy")


def _first(item: dict[str, Any]) -> rules.Decision:
    first = item["first"]
    return rules.Decision(item["number"], first["action"], first["reason"],
                          {k: date.fromisoformat(v) for k, v in first["dates"].items()},
                          source=first["source"], waiting_on=first["waiting_on"])


def _fixture() -> dict[str, Any]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_fixture_keeps_numbers_roles_kinds_and_times_only() -> None:
    doc = _fixture()
    text = FIXTURE.read_text(encoding="utf-8")
    for word in ('"login"', '"title"', '"body"', '"labels"', '"author"', '"user"'):
        assert word not in text
    kinds = {e["kind"] for t in doc["threads"] for e in t[pr_activity.FIELD]["events"]}
    assert kinds <= set(pr_activity.KINDS)
    assert len(doc["threads"]) == 55 and doc["as_of"] == "2026-12-16T06:22:48Z"


def test_the_55_waiting_threads_match_the_hand_check(policy: dict[str, Any]) -> None:
    doc = _fixture()
    now = datetime.fromisoformat(doc["as_of"])
    expected = {n: action for action, numbers in EXPECTED.items() for n in numbers}
    got = {t["number"]: pr_activity.revise(_first(t), BUILDER.as_thread(t), now, policy).action for t in doc["threads"]}
    assert set(got) == set(expected) | LEFT_FOR_READING
    first_wrong = sum(1 for t in doc["threads"] if t["number"] in expected and t["first"]["action"] != expected[t["number"]])
    assert first_wrong == 32  # the issue alone: 32 of the 54 wrong
    assert {n: a for n, a in got.items() if n in expected and a != expected[n]} == {}


def _thread(number: int = 7, *, maintainer_opened: bool = False, posts: list[tuple[str, bool]] | None = None,
            prs: list[dict[str, Any]] | None = None, events: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    posts = posts if posts is not None else [("2026-11-01T10:00:00Z", True)]
    thread: dict[str, Any] = {
        "number": number, "is_pr": False, "labels": [], "title": "", "body": "", "updated_at": "2026-12-01T00:00:00Z",
        "author": {"login": "a", "association": "NONE", "maintainer": maintainer_opened},
        "created_at": "2026-10-30T10:00:00Z",
        "comments": [{"id": i, "created_at": at, "body": "", "author": {"login": "m" if m else "c", "maintainer": m}}
                     for i, (at, m) in enumerate(posts)],
    }
    if prs is not None:
        thread[pr_activity.FIELD] = {"prs": prs, "events": events or []}
    return thread


FOLLOW = rules.Decision(7, rules.FOLLOW_UP_DUE, "request_unanswered", {"requested_on": date(2026, 11, 1)})


def _pr(n: int, state: str = "open", merged_at: str | None = None) -> dict[str, Any]:
    return {"pr": n, "state": state, "merged_at": merged_at}


def _ev(pr: int, at: str, maintainer: bool, kind: str = "comment") -> dict[str, Any]:
    return {"pr": pr, "at": at, "maintainer": maintainer, "kind": kind}


def test_contributor_commit_in_an_open_pull_request_is_an_answer(policy: dict[str, Any]) -> None:
    thread = _thread(prs=[_pr(9)], events=[_ev(9, "2026-12-12T09:00:00Z", False, "commit")])
    got = pr_activity.revise(FOLLOW, thread, NOW, policy)
    assert (got.action, got.reason, got.where) == (rules.NO_ACTION, "recent_activity", 9)


def test_contributor_last_long_ago_waits_on_the_maintainers(policy: dict[str, Any]) -> None:
    thread = _thread(prs=[_pr(9)], events=[_ev(9, "2026-12-04T09:00:00Z", False, "force-push")])
    got = pr_activity.revise(FOLLOW, thread, NOW, policy)
    assert (got.action, got.where, got.dates["reply_due"]) == (rules.MAINTAINER_REPLY_PENDING, 9, date(2026, 12, 11))


def test_maintainer_review_long_ago_is_a_follow_up_in_that_pull_request(policy: dict[str, Any]) -> None:
    waiting = rules.Decision(7, rules.MAINTAINER_REPLY_PENDING, "contributor_waiting", {})
    thread = _thread(posts=[("2026-11-01T10:00:00Z", False)], prs=[_pr(9)],
                     events=[_ev(9, "2026-12-04T09:00:00Z", True, "review")])
    got = pr_activity.revise(waiting, thread, NOW, policy)
    assert (got.action, got.reason, got.where) == (rules.FOLLOW_UP_DUE, "maintainer_acted_last", 9)


def test_merged_after_the_last_post_with_nothing_open_needs_nothing(policy: dict[str, Any]) -> None:
    thread = _thread(prs=[_pr(9, "merged", "2026-11-03T00:00:00Z"), _pr(8, "closed")])
    got = pr_activity.revise(FOLLOW, thread, NOW, policy)
    assert (got.action, got.reason, got.where) == (rules.NO_ACTION, "pr_merged", 9)
    older = _thread(prs=[_pr(9, "merged", "2026-10-31T00:00:00Z")])  # merged before the request: still owed
    assert pr_activity.revise(FOLLOW, older, NOW, policy) == FOLLOW


def test_maintainer_opened_issue_with_nobody_asked_needs_nothing(policy: dict[str, Any]) -> None:
    thread = _thread(maintainer_opened=True, prs=[])
    assert pr_activity.revise(FOLLOW, thread, NOW, policy).reason == "nobody_asked"


def test_window_comes_from_policy_and_bots_do_not_count(policy: dict[str, Any]) -> None:
    thread = _thread(posts=[("2026-11-01T10:00:00Z", True), ("2026-12-15T10:00:00Z", False)], prs=[_pr(9)])
    thread["comments"][-1]["author"]["login"] = "ci-helper[bot]"
    assert pr_activity.revise(FOLLOW, thread, NOW, policy) == FOLLOW  # the bot comment is not an answer
    longer = copy.deepcopy(policy)
    longer["windows"]["follow_up_days"] = 60
    assert pr_activity.revise(FOLLOW, thread, NOW, longer).action == rules.NO_ACTION


def test_threads_without_activity_or_outside_the_actions_are_untouched(policy: dict[str, Any]) -> None:
    assert pr_activity.revise(FOLLOW, _thread(), NOW, policy) == FOLLOW
    ready = rules.Decision(7, rules.READY_TO_VERIFY, rules.FIX_RELEASED, {})
    assert pr_activity.revise(ready, _thread(prs=[_pr(9)]), NOW, policy) == ready


def test_mentions_match_whole_numbers_only() -> None:
    assert pr_activity.mentions("Fixes #12.", 12)
    assert pr_activity.mentions("see https://github.com/o/r/issues/12", 12)
    assert not pr_activity.mentions("#123 and #1", 12)


def test_sweep_decides_again_with_pull_request_activity(policy: dict[str, Any]) -> None:
    """Old code ignored the pull requests and kept FOLLOW_UP_DUE for a contributor who pushed this week."""
    thread = _thread(posts=[("2026-11-01T10:00:00Z", True)], prs=[_pr(9)],
                     events=[_ev(9, "2026-12-14T09:00:00Z", False, "commit")])
    thread["labels"] = ["status:contributor-in-progress"]
    snapshot = {"repo": "o/r", "latest_release": None, "threads": [thread]}
    report = ReadReport(outcomes=[ReadOutcome(7, source="label")], session_id="t")
    (_, decision), = decide_all(snapshot, report, NOW, policy)
    assert decision is not None and (decision.action, decision.where) == (rules.NO_ACTION, 9)


class FakeClient:
    """Timelines keyed by number; records every call."""

    def __init__(self, timelines: dict[int, list[dict[str, Any]]]) -> None:
        self.timelines, self.calls = timelines, []

    def timeline(self, owner: str, repo: str, number: int) -> list[dict[str, Any]]:
        self.calls.append(number)
        return self.timelines.get(number, [])

    def issue(self, owner: str, repo: str, number: int) -> dict[str, Any]:
        raise AssertionError("cross-references carry the pull request head")


def _xref(number: int, at: str, merged_at: str | None = None) -> dict[str, Any]:
    return {"event": "cross-referenced", "created_at": at,
            "source": {"issue": {"number": number, "pull_request": {"merged_at": merged_at}, "created_at": at,
                                 "closed_at": merged_at, "user": {"login": "c"}, "author_association": "NONE",
                                 "repository": {"full_name": "o/r"}}}}


def test_collector_reads_events_without_text_or_names_and_drops_the_future(policy: dict[str, Any]) -> None:
    client = FakeClient({
        7: [_xref(9, "2026-12-01T00:00:00Z"), _xref(10, "2026-12-20T00:00:00Z")],  # #10 appears after the clock
        9: [{"event": "reviewed", "user": {"login": "m"}, "author_association": "MEMBER",
             "submitted_at": "2026-12-02T00:00:00Z", "body": "secret words"},
            {"event": "line-commented", "comments": [{"user": {"login": "c"}, "author_association": "NONE",
                                                      "created_at": "2026-12-03T00:00:00Z", "body": "x"}]},
            {"event": "commented", "user": {"login": "ci[bot]"}, "author_association": "NONE",
             "created_at": "2026-12-04T00:00:00Z"},
            {"event": "head_ref_force_pushed", "actor": {"login": "m"}, "created_at": "2026-12-05T00:00:00Z"},
            {"event": "committed", "committer": {"date": "2026-12-30T00:00:00Z"}}],
    })
    snapshot = {"repo": "o/r", "threads": [_thread()]}
    assert pr_activity.collect(client, snapshot, [7], NOW, policy) == 1
    got = snapshot["threads"][0][pr_activity.FIELD]
    assert got["prs"] == [_pr(9)]
    assert [(e["kind"], e["maintainer"]) for e in got["events"]] == [
        ("opened", False), ("review", True), ("inline", False), ("force-push", True)]
    assert "secret" not in json.dumps(got) and '"m"' not in json.dumps(got)
    assert client.calls == [7, 9]


def test_digest_line_names_the_pull_request_in_both_languages() -> None:
    item = {"reason": "recent_activity", "dates": {"acted_on": "2026-12-14"}, "release_tag": None, "source": "reading",
            "pr": 977}
    assert digest.line(item, "en").endswith("(in pull request #977)")
    assert digest.line(item, "ms").endswith("(dalam permintaan tarik #977)")


@pytest.mark.parametrize("lang", config.LANGS)
def test_digest_prints_every_decision_changed_by_pull_requests(policy: dict[str, Any], lang: str) -> None:
    """The live sweep of 17 December 2026 stopped here: one reason text asked for a date the decision did not have."""
    doc = _fixture()
    now = datetime.fromisoformat(doc["as_of"])
    rows = [(ReadOutcome(t["number"]), pr_activity.revise(_first(t), BUILDER.as_thread(t), now, policy))
            for t in doc["threads"]]
    assert {"pr_merged", "recent_activity", "maintainer_acted_last", "contributor_acted_last"} <= {
        d.reason for _, d in rows}
    built = digest.build("o/r", now, "fixture", "model", rows)
    text = digest.render_md(built, lang, list(rules.ACTIONS))
    assert all(f"#{t['number']}" in text for t in doc["threads"])
    assert "{" not in "".join(digest.line(i, lang) for i in built["items"])


def test_unknown_kind_in_policy_is_refused(policy: dict[str, Any]) -> None:
    bad = copy.deepcopy(policy)
    bad["pr_activity"]["kinds"] = ["opened", "emoji"]
    with pytest.raises(ValueError, match="emoji"):
        pr_activity.settings(bad)


def test_with_pr_activity_reads_only_the_waiting_threads(policy: dict[str, Any]) -> None:
    waiting, done = _thread(7), _thread(8)
    snapshot = {"repo": "o/r", "latest_release": None, "threads": [waiting, done]}
    report = ReadReport(outcomes=[ReadOutcome(7), ReadOutcome(8)], session_id="t")
    rows = [(report.outcomes[0], FOLLOW), (report.outcomes[1], rules.Decision(8, rules.NO_ACTION, "nothing_pending"))]
    client = FakeClient({})
    _, read = with_pr_activity(client, snapshot, report, rows, NOW, policy)
    assert read == 1 and client.calls == [7] and pr_activity.FIELD not in done


def test_fixture_builder_strips_text(policy: dict[str, Any]) -> None:
    module = BUILDER
    snapshot = {"repo": "o/r", "threads": [_thread(7), _thread(8)]}
    digest_doc = {"as_of": "2026-12-16T06:22:48Z", "items": [
        {"number": 7, "action": rules.FOLLOW_UP_DUE, "reason": "r", "dates": {}, "source": "label", "waiting_on": None},
        {"number": 8, "action": rules.NO_ACTION, "reason": "r", "dates": {}, "source": "label", "waiting_on": None}]}
    doc = module.build(snapshot, digest_doc, FakeClient({}), policy)
    assert [t["number"] for t in doc["threads"]] == [7]
    assert json.loads(module.dump(doc)) == doc and '"login"' not in module.dump(doc)
    assert module.as_thread(doc["threads"][0])["comments"][0]["author"] == {"maintainer": True}
