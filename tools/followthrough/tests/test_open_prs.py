"""Open pull requests decided from their own activity (ADR 0027): the code rule, the last-message guard,
coverage, the sweep and one digest line for an issue and its pull request."""

from __future__ import annotations

import copy
import importlib.util
import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from followthrough import config, coverage, digest, measure, open_prs, page, pr_activity, pr_reading, rules, telemetry
from followthrough.agents import Deadline, ReadOutcome, ReadReport, write_agents_json
from followthrough.ledger import Ledger
from followthrough.spend import Spend, TurnCost
from followthrough.sweep import add_last_messages, decide_all, plan_drafts

from fake_anthropic import FakeAnthropic

NOW = datetime(2026, 12, 16, 6, 0, tzinfo=UTC)
N = 900


@pytest.fixture
def policy() -> dict[str, Any]:
    return copy.deepcopy(config.load("policy"))


def _at(days: float) -> str:
    return (NOW - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _pr(events: list[tuple[float, bool, str, str]], *, draft: bool = False, opened: float = 30) -> dict[str, Any]:
    """An open pull request opened by a contributor `opened` days ago, with (days ago, maintainer, kind, state)."""
    acts = [{"pr": N, "at": _at(opened), "maintainer": False, "kind": "opened"}]
    for days, maintainer, kind, state in events:
        event = {"pr": N, "at": _at(days), "maintainer": maintainer, "kind": kind}
        if state:
            event["state"] = state
        acts.append(event)
    return {"number": N, "is_pr": True, "draft": draft, "created_at": _at(opened), "labels": [],
            "author": {"login": "c", "maintainer": False}, "body": "", "comments": [],
            pr_activity.FIELD: {"prs": [{"pr": N, "state": "open", "merged_at": None}], "events": acts}}


def test_contributor_acted_last_long_ago_waits_on_the_maintainers(policy: dict[str, Any]) -> None:
    d = open_prs.decide(_pr([(12, True, "review", "commented"), (9, False, "commit", "")]), NOW, policy, None)
    assert (d.action, d.reason, d.source) == (rules.MAINTAINER_REPLY_PENDING, "contributor_acted_last", "pr_activity")


def test_anyone_acting_inside_the_window_needs_nothing(policy: dict[str, Any]) -> None:
    for maintainer in (True, False):
        d = open_prs.decide(_pr([(2, maintainer, "comment", "")]), NOW, policy, None)
        assert (d.action, d.reason) == (rules.NO_ACTION, "recent_activity")


def test_change_request_as_the_last_word_is_a_follow_up_without_a_reading(policy: dict[str, Any]) -> None:
    pr = _pr([(20, True, "comment", ""), (10, True, "review", "changes_requested")])
    d = open_prs.decide(pr, NOW, policy, None)
    assert (d.action, d.reason) == (rules.FOLLOW_UP_DUE, "changes_requested")
    assert d.dates["acted_on"].isoformat() == _at(10)[:10]


@pytest.mark.parametrize("later", [("review", "approved"), ("review", "commented"), ("comment", "")])
def test_a_later_maintainer_message_has_to_be_read_before_the_change_request_counts(
        policy: dict[str, Any], later: tuple[str, str]) -> None:
    pr = _pr([(20, True, "review", "changes_requested"), (10, True, *later)])
    assert open_prs.first_look(pr, NOW, policy) == open_prs.NEEDS_READING


def test_maintainer_wrote_last_without_a_quoted_request_is_not_a_follow_up(policy: dict[str, Any]) -> None:
    pr = _pr([(10, True, "comment", "")])
    assert open_prs.decide(pr, NOW, policy, None) is None  # needs a reading, has none: not read, not a follow-up
    for verdict in (open_prs.Verdict(False, False), open_prs.Verdict(True, False)):
        d = open_prs.decide(pr, NOW, policy, verdict)
        assert (d.action, d.reason) == (rules.NO_ACTION, "maintainer_wrote_last")
    d = open_prs.decide(pr, NOW, policy, open_prs.Verdict(True, True))
    assert (d.action, d.reason) == (rules.FOLLOW_UP_DUE, "maintainer_asked")


def test_draft_needs_nothing_unless_the_policy_says_otherwise(policy: dict[str, Any]) -> None:
    pr = _pr([(9, False, "commit", "")], draft=True)
    assert open_prs.decide(pr, NOW, policy, None).reason == "draft"
    policy["open_prs"]["drafts_no_action"] = False
    assert open_prs.decide(pr, NOW, policy, None).action == rules.MAINTAINER_REPLY_PENDING


def test_windows_come_from_the_policy(policy: dict[str, Any]) -> None:
    pr = _pr([(9, False, "comment", "")])
    policy["windows"]["maintainer_reply_days"] = 10
    assert open_prs.decide(pr, NOW, policy, None).reason == "recent_activity"


def test_acts_of_other_pull_requests_that_name_it_do_not_count(policy: dict[str, Any]) -> None:
    pr = _pr([(9, False, "comment", "")])
    pr[pr_activity.FIELD]["events"].append({"pr": N + 1, "at": _at(1), "maintainer": True, "kind": "comment"})
    assert open_prs.decide(pr, NOW, policy, None).action == rules.MAINTAINER_REPLY_PENDING


def test_last_message_quote_must_be_found_word_for_word() -> None:
    message = {"at": _at(10), "kind": "review", "text": "Please rebase on dev and add a test for the empty case."}
    ok = pr_reading.LastMessage(number=N, asks_author=True, quote="Please rebase on dev")
    assert pr_reading.check(ok, message, 200) == open_prs.Verdict(True, True)
    for quote in (None, "", "Please rebase onto dev", "Please rebase on dev" * 20):
        reading = pr_reading.LastMessage(number=N, asks_author=True, quote=quote)
        assert not pr_reading.check(reading, message, 200).follow_up


def test_open_prs_with_activity_never_go_to_the_issue_reader(policy: dict[str, Any]) -> None:
    pr = _pr([(9, False, "commit", "")])
    issue = {"number": 5, "is_pr": False, "labels": [], "updated_at": _at(1), "created_at": _at(30),
             "author": {"maintainer": False}, "comments": []}
    plain_pr = {**{k: v for k, v in pr.items() if k != pr_activity.FIELD}, "number": 7, "updated_at": _at(2)}
    snapshot = {"repo": "o/r", "threads": [{**pr, "updated_at": _at(9)}, issue, plain_pr]}
    to_read, skipped = coverage.split(snapshot, policy, [N, 5, 7], NOW)
    assert to_read == [7, 5] and [(o.number, o.source) for o in skipped] == [(N, "pr_activity")]
    policy["open_prs"]["enabled"] = False
    assert coverage.split(snapshot, policy, [N], NOW)[0] == [N]


def test_sweep_decides_open_prs_and_coverage_counts_them(policy: dict[str, Any]) -> None:
    waiting = _pr([(10, True, "comment", "")])
    snapshot = {"repo": "o/r", "threads": [waiting]}
    report = ReadReport([ReadOutcome(N, source="pr_activity")], "s")
    rows = decide_all(snapshot, report, NOW, policy, {N: open_prs.Verdict(True, True)})
    assert rows[0][1].action == rules.FOLLOW_UP_DUE
    assert coverage.coverage(rows)["parts"]["decided_by_pr_activity"] == 1
    unread = decide_all(snapshot, report, NOW, policy, {})
    assert unread[0][1] is None and coverage.coverage(unread)["parts"]["read_failed"] == 1


def _pair(issue_where: int | None, prs: tuple[int, ...] = (N,)) -> tuple[dict[int, Any], rules.Decision]:
    issue = {"number": 40, "is_pr": False, pr_activity.FIELD: {
        "prs": [{"pr": n, "state": "open", "merged_at": None} for n in prs], "events": []}}
    threads = {40: issue, **{n: {**_pr([]), "number": n} for n in prs}}
    return threads, rules.Decision(40, rules.FOLLOW_UP_DUE, "maintainer_acted_last", where=issue_where)


def _joined(policy: dict[str, Any], issue_where: int | None, theirs: rules.Decision | None,
            prs: tuple[int, ...] = (N,)) -> dict[int, rules.Decision | None]:
    threads, issue = _pair(issue_where, prs)
    others = [(ReadOutcome(n), rules.Decision(n, rules.NO_ACTION, "draft")) for n in prs if n != N]
    rows = [(ReadOutcome(40), issue), (ReadOutcome(N), theirs), *others]
    return {o.number: d for o, d in open_prs.join(rows, threads, policy)}


def test_an_issue_decided_in_its_pull_request_takes_that_decision_and_one_line(policy: dict[str, Any]) -> None:
    held = rules.Decision(N, rules.NO_ACTION, "maintainer_wrote_last", source="pr_activity")
    got = _joined(policy, N, held)
    assert (got[40].action, got[40].where, got[N].folded_into) == (rules.NO_ACTION, N, 40)
    assert _joined(policy, N, None)[40] is None  # the message was not read: the issue is not read either
    two = _joined(policy, N, held, (N, N + 1))
    assert (two[40].action, two[N].folded_into, two[N + 1].folded_into) == (rules.NO_ACTION, 40, None)


def test_an_issue_decided_by_its_own_posts_keeps_its_decision(policy: dict[str, Any]) -> None:
    theirs = rules.Decision(N, rules.MAINTAINER_REPLY_PENDING, "contributor_acted_last", source="pr_activity")
    got = _joined(policy, None, theirs)
    assert (got[40].action, got[N].folded_into) == (rules.FOLLOW_UP_DUE, 40)
    policy["open_prs"]["one_line_per_pair"] = False
    assert _joined(policy, None, theirs)[N].folded_into is None


def test_a_folded_pull_request_is_not_counted_listed_or_drafted_again(policy: dict[str, Any], tmp_path: Path) -> None:
    pr = rules.Decision(N, rules.FOLLOW_UP_DUE, "changes_requested", {"acted_on": NOW.date()}, source="pr_activity")
    threads, issue = _pair(N)
    rows = open_prs.join([(ReadOutcome(40), issue), (ReadOutcome(N), pr)], threads, policy)
    built = digest.build("o/r", NOW, "live", "model", rows)
    assert built["counts"][rules.FOLLOW_UP_DUE] == 1 and built["folded_prs"] == 1 and built["threads"] == 2
    md, html = digest.render_md(built, "en", [rules.FOLLOW_UP_DUE]), page.render(built, None, "en", [rules.FOLLOW_UP_DUE])
    assert "- #40: " in md and f"#{N})" in md and f"- #{N}:" not in md
    assert html.count(f'#{N}') == 1 and '#40' in html
    whole = {40: {**_pr([]), **threads[40]}, N: threads[N]}
    with Ledger(tmp_path / "ledger.db", prefix="t", expiry_days=30) as ledger:
        plan = plan_drafts({"repo": "o/r", "threads": list(whole.values())}, rows, ledger, NOW, [rules.FOLLOW_UP_DUE])
    assert [d.number for d in plan.todo] == [40]


def _read(tmp_path: Path, policy: dict[str, Any], fake: FakeAnthropic, texts: dict[int, str]) -> Any:
    snapshot = {"repo": "o/r", "threads": [
        {**_pr([]), "number": n, open_prs.MESSAGE: {"at": _at(10), "kind": "comment", "text": text}}
        for n, text in texts.items()]}
    return pr_reading.read_last_messages(snapshot, list(texts), root=tmp_path, spend=Spend(tmp_path, "s"), now=NOW,
                                         config_path=write_agents_json(tmp_path, base_url=fake.base_url),
                                         policy=policy)


def test_the_subagent_sees_one_message_and_its_verdict_is_cached(
        policy: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    texts = {N: "Please add a test.", N + 1: "Thanks, looks fine."}
    said = {N: "Please add a test.", N + 1: "Please add a test."}  # the second quote is not in its message
    fake = FakeAnthropic(lambda n: json.dumps({"number": n, "asks_author": True, "quote": said.get(n)}),
                         calls={"get_last_message": lambda text: {"number": int(re.findall(r"#(\d+)", text)[0])}})
    try:
        report = _read(tmp_path, policy, fake, texts)
        assert report.verdicts == {N: open_prs.Verdict(True, True), N + 1: open_prs.Verdict(True, False)}
        assert (report.counts()["read"], report.counts()["asks_without_quote"], report.failed) == (2, 1, [])
        sent = len(fake.requests)
        again = _read(tmp_path, policy, fake, texts)
        assert again.verdicts == report.verdicts and again.from_cache == 1 and len(fake.requests) > sent
        saved = (tmp_path / policy["open_prs"]["readings_cache"]).read_text(encoding="utf-8")
        assert "Please" not in saved and "Thanks" not in saved
    finally:
        fake.close()


def test_a_quote_that_is_not_in_the_message_is_sent_back_and_never_cached(
        policy: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    message = {"at": _at(10), "kind": "comment", "text": "Please add\na test."}
    captured: dict[str, Any] = {}
    submit = pr_reading._submit_verdict(captured, message, 200)
    assert submit(number=N, asks_author=True, quote="Add a test")["received"] is False
    assert submit(number=N, asks_author=True, quote="Please add a test.")["received"] is True  # only the line break differs
    assert submit(number=N, asks_author=False, quote="null")["received"] is True and captured["quote"] is None
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    fake = FakeAnthropic(lambda n: json.dumps({"number": n, "asks_author": True, "quote": "Add a test"}))
    try:
        assert not _read(tmp_path, policy, fake, {N: message["text"]}).verdicts[N].follow_up
        assert _read(tmp_path, policy, fake, {N: message["text"]}).from_cache == 0
    finally:
        fake.close()


class _Client:
    """Timelines by pull request number; `each` as in `GitHub.each`."""

    def __init__(self, timelines: dict[int, list[dict[str, Any]]]) -> None:
        self.timelines, self.asked = timelines, []

    def timeline(self, owner: str, repo: str, number: int) -> list[dict[str, Any]]:
        self.asked.append(number)
        return self.timelines[number]

    def each(self, read: Any, items: list[Any]) -> list[Any]:
        return [read(item) for item in items]


def test_collect_keeps_review_states_and_the_last_maintainer_text_with_one_request_each(policy: dict[str, Any]) -> None:
    def review(days: float, login: str, association: str, state: str, body: str) -> dict[str, Any]:
        return {"event": "reviewed", "user": {"login": login}, "author_association": association, "state": state,
                "submitted_at": _at(days), "body": body}

    pr = {k: v for k, v in _pr([]).items() if k != pr_activity.FIELD}
    client = _Client({N: [review(12, "m", "MEMBER", "CHANGES_REQUESTED", "old"), review(9, "m", "MEMBER", "COMMENTED", "new"),
                          review(8, "x", "NONE", "COMMENTED", "someone else"), review(-1, "m", "MEMBER", "APPROVED", "future")]})
    snapshot = {"repo": "o/r", "threads": [pr, {"number": 5, "is_pr": False}]}
    open_prs.collect(client, snapshot, NOW, policy)
    assert client.asked == [N] and pr_activity.FIELD not in snapshot["threads"][1]
    assert [e.get("state") for e in pr[pr_activity.FIELD]["events"]] == [None, "changes_requested", "commented", "commented"]
    assert pr[open_prs.MESSAGE] == {"at": _at(9), "kind": "review", "text": "new"}


def test_a_limit_before_the_last_message_is_reported_and_its_cost_is_counted(
        policy: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    waiting = {**_pr([(10, True, "comment", "")]), open_prs.MESSAGE: {"at": _at(10), "kind": "comment", "text": "x"}}
    snapshot = {"repo": "o/r", "threads": [waiting]}
    late = Deadline(at=float("-inf"), message="too late")
    last = pr_reading.read_last_messages(snapshot, [N], root=tmp_path, config_path=write_agents_json(tmp_path),
                                         spend=Spend(tmp_path, "s"), now=NOW, policy=policy, deadline=late)
    assert (last.not_reached, last.failed, last.stopped) == ([N], [], "too late")
    report = ReadReport([ReadOutcome(N, source="pr_activity")], "s")
    add_last_messages(report, last)
    rows = decide_all(snapshot, report, NOW, policy, last.verdicts)
    assert report.stopped == "too late" and coverage.coverage(rows)["parts"]["not_reached"] == 1
    last.turns.append(pr_reading.Turn(N, TurnCost("m", 10, 2, 0.25, False), True))
    built = digest.build("o/r", NOW, "live", "model", rows, extra={"last_message": last.counts()})
    metrics = measure.build(repo="o/r", mode="live", started=NOW, finished=NOW, digest=built, outcomes=report.outcomes,
                            reading={"usd": 0.5}, requests=None, limits={"max_minutes": 20, "usd_max_per_sweep": 1.0})
    assert metrics["usd"] == 0.75 and metrics["last_message"]["input_tokens"] == 10
    told = telemetry.build("s", NOW, [], [], [], last.turns)
    assert told["totals"]["usd"] == 0.25 and told["turns"][0]["kind"] == "last_message" and told["turns"][0]["ok"]


def test_a_new_prompt_or_model_reads_the_message_again(tmp_path: Path) -> None:
    message = {"at": _at(10), "kind": "comment", "text": "x"}
    pr_reading.VerdictCache(tmp_path / "c.json", "o/r", "one").put(N, message, open_prs.Verdict(True, True))
    assert pr_reading.VerdictCache(tmp_path / "c.json", "o/r", "one").get(N, message) == open_prs.Verdict(True, True)
    assert pr_reading.VerdictCache(tmp_path / "c.json", "o/r", "two").get(N, message) is None


def test_every_new_reason_has_a_line_in_both_languages() -> None:
    for lang in ("en", "ms"):
        for reason in ("draft", "changes_requested", "maintainer_asked", "maintainer_wrote_last"):
            assert config.t(f"reasons.{reason}", lang, acted_on="2026-12-01")


def test_last_message_prompt_is_separate_from_the_issue_reader() -> None:
    prompts = config.load("prompts")
    assert "asks_author" in prompts["last_message"]["instructions"]
    assert "asks_author" not in prompts["reader"]["instructions"]
    assert set(json.loads(prompts["last_message"]["message"].format(number=1).strip().splitlines()[-1])) == {
        "number", "asks_author", "quote"}


# -- the 125 open pull requests of 16 December 2026 ------------------------------------------------------------

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures/open-prs-2026-12-16.json"
AS_OF = datetime(2026, 12, 16, 6, 22, 48, tzinfo=UTC)
# Hand check of every open pull request as of that moment (who acted last, how long ago, last word).
# Contributor acted last 7 days or more ago -> waiting on the maintainers:
HAND_WAITING = [732, 738, 866, 867, 919, 921, 977, 978, 984, 991, 992, 993, 994]
# Maintainer acted last 7 days or more ago and their last word is a change request -> follow-up without a reading:
HAND_CHANGES_REQUESTED = [755, 1003, 1018, 1036]
# Maintainer acted last 7 days or more ago; the hand reading of the last message: asks the author / does not.
HAND_ASKS = [735, 750, 865, 885, 886, 894, 920, 923, 980]
HAND_HELD = [652, 749, 855, 878, 970, 971, 972, 996, 1037, 1039]
# The model says these ask the author; the hand reading says the work is held for the maintainers (ADR 0027).
READ_DIFFERENTLY: set[int] = {878}
HAND_DRAFTS = [721, 760, 1000, 1013, 1014, 1015, 1154]
# The fixture has the draft flag of a day later: #1149 became a draft in between. No action either way.
DRAFT_SINCE = [1149]


def _script(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fixture_prs() -> tuple[dict[int, dict[str, Any]], dict[int, open_prs.Verdict]]:
    builder, doc = _script("open_prs_fixture"), json.loads(FIXTURE.read_text(encoding="utf-8"))
    verdicts = {i["number"]: builder.verdict_of(i) for i in doc["threads"]}
    return ({i["number"]: builder.as_thread(i) for i in doc["threads"]},
            {n: v for n, v in verdicts.items() if v is not None})


def _fixture_rows(policy: dict[str, Any]) -> dict[int, rules.Decision | None]:
    threads, verdicts = _fixture_prs()
    return {n: open_prs.decide(t, AS_OF, policy, verdicts.get(n)) for n, t in threads.items()}


def test_fixture_keeps_no_text_and_no_names() -> None:
    raw = FIXTURE.read_text(encoding="utf-8")
    for key in ('"title"', '"body"', '"login"', '"user"', '"author"', '"quote"', '"text"'):
        assert key not in raw


def test_the_code_decides_every_open_pull_request_the_hand_check_decides(policy: dict[str, Any]) -> None:
    rows = _fixture_rows(policy)
    assert len(rows) == 125
    pick = lambda action, reason=None: sorted(n for n, d in rows.items()
                                              if d and d.action == action and (reason is None or d.reason == reason))
    assert pick(rules.MAINTAINER_REPLY_PENDING) == HAND_WAITING
    assert pick(rules.FOLLOW_UP_DUE, "changes_requested") == HAND_CHANGES_REQUESTED
    assert pick(rules.NO_ACTION, "draft") == sorted(HAND_DRAFTS + DRAFT_SINCE)
    read = sorted(n for n, d in rows.items() if d is None or d.reason in ("maintainer_asked", "maintainer_wrote_last"))
    assert read == sorted(HAND_ASKS + HAND_HELD)
    assert all(d is not None for d in rows.values()), "every open pull request has a decision"


def test_the_recorded_readings_find_every_request_the_hand_reading_found(policy: dict[str, Any]) -> None:
    _, verdicts = _fixture_prs()
    asks = {n for n, v in verdicts.items() if v.follow_up}
    assert set(HAND_ASKS) - asks == set()
    assert asks - set(HAND_ASKS) == READ_DIFFERENTLY


def test_issues_and_pull_requests_of_one_day_give_one_list(policy: dict[str, Any]) -> None:
    """The 55 waiting issues and the 125 open pull requests together: one line per piece of work."""
    base = _script("follow_up_fixture")
    doc = json.loads((ROOT / "fixtures/follow-up-2026-12-16.json").read_text(encoding="utf-8"))
    threads, verdicts = _fixture_prs()
    rows: list[Any] = [(ReadOutcome(n), open_prs.decide(t, AS_OF, policy, verdicts.get(n))) for n, t in threads.items()]
    for item in doc["threads"]:
        if item["number"] in threads:  # an open pull request the old sweep had read like an issue
            continue
        issue = {**base.as_thread(item), "is_pr": False}
        first = rules.Decision(item["number"], item["first"]["action"], item["first"]["reason"])
        rows.append((ReadOutcome(item["number"]), pr_activity.revise(first, issue, AS_OF, policy)))
        threads[item["number"]] = issue
    joined = open_prs.join(rows, threads, policy)
    decided = {o.number: d for o, d in joined}
    pairs = {740: 750, 754: 755, 1002: 1003, 1035: 1036, 926: 977, 927: 978, 940: 984}
    assert all(decided[pr].folded_into == issue for issue, pr in pairs.items())
    assert decided[567].where == 855 and decided[567].action == decided[855].action  # left open by ADR 0026
    lines = {a: sorted(n for n, d in decided.items() if d.action == a and d.folded_into is None) for a in rules.ACTIONS}
    assert len(lines[rules.FOLLOW_UP_DUE]) == 16 + len(READ_DIFFERENTLY)
    assert len(lines[rules.MAINTAINER_REPLY_PENDING]) == 27
    assert lines[rules.TAKEOVER_ALLOWED] == [811]


def test_labels_reader_decides_every_pull_request_without_reading_a_message(policy: dict[str, Any]) -> None:
    """ADR 0028: with no message read, a maintainer writing last is no follow-up unless it was a change request."""
    threads, _ = _fixture_prs()
    snapshot = {"repo": "openminion/openminion", "threads": list(threads.values())}
    verdicts = open_prs.unread_verdicts(snapshot, AS_OF, policy)
    assert sorted(verdicts) == sorted(HAND_ASKS + HAND_HELD)
    rows = {n: open_prs.decide(t, AS_OF, policy, verdicts.get(n)) for n, t in threads.items()}
    assert all(d is not None for d in rows.values())
    unread = sorted(n for n, d in rows.items() if d and d.reason == "maintainer_wrote_last_unread")
    assert unread == sorted(HAND_ASKS + HAND_HELD)
    assert all(rows[n].action == rules.NO_ACTION for n in unread)
    follow_ups = sorted(n for n, d in rows.items() if d and d.action == rules.FOLLOW_UP_DUE)
    assert follow_ups == HAND_CHANGES_REQUESTED
