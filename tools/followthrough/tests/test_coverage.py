"""Coverage (ADR 0021): what the rules decide without the model is not sent to it, the oldest threads are read
first, and metrics.json names every part of the coverage share."""

import copy
import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from followthrough import agents, config, coverage, measure, sweep
from followthrough.agents import ReadOutcome, ReadReport
from followthrough.rules import (
    FIX_RELEASED,
    FOLLOW_UP_DUE,
    NO_ACTION,
    READY_TO_VERIFY,
    Decision,
)
from followthrough.state import Checked, ThreadState, verify

ROOT = Path(__file__).resolve().parents[1]
CACHE = {"enabled": True, "cache_dir": "state/readings"}
NOW = datetime(2026, 11, 20, 9, tzinfo=UTC)


@pytest.fixture()
def snap():
    return json.loads((ROOT / "fixtures/sandbox-repo.json").read_text(encoding="utf-8"))


@pytest.fixture()
def good(snap):
    states = json.loads((ROOT / "fixtures/sandbox-states.json").read_text(encoding="utf-8"))
    return {o.number: o for o in sweep.read_with_states(snap, states).outcomes}


def _policy(**sweep_cfg):
    policy = copy.deepcopy(config.load("policy"))
    policy["sweep"].update(sweep_cfg)
    return policy


def _fake_reader(monkeypatch, good, calls):
    def fake_read(snapshot, numbers, **kwargs):
        numbers = list(numbers)
        calls.append(numbers)
        return ReadReport(outcomes=[good[n] for n in numbers], session_id="s")

    monkeypatch.setattr(agents, "read_threads", fake_read)
    monkeypatch.setattr(agents, "write_agents_json", lambda root, models: root / "agents.json")


def _labelled(snap, number, label):
    for thread in snap["threads"]:
        if thread["number"] == number:
            thread["labels"] = [label]
    return snap


def test_threads_the_rules_decide_alone_never_reach_the_model(tmp_path, snap, good, monkeypatch):
    """#105 has its fix in the latest release; #101 carries one mapped status label that asks for no follow-up."""
    calls: list[list[int]] = []
    _fake_reader(monkeypatch, good, calls)
    snap = _labelled(snap, 101, "status:maintainer-investigation")
    report = sweep.read_with_model(snap, NOW, tmp_path, CACHE, policy=_policy(skip_model=["release", "label"]))
    assert 105 not in calls[0] and 101 not in calls[0]
    sources = {o.number: o.source for o in report.outcomes}
    assert sources[105] == coverage.RELEASE and sources[101] == coverage.LABEL
    counts = report.counts()
    assert counts["decided_without_model"] == 2 and counts["failed"] == 0 and counts["threads"] == 6


def test_the_oldest_unchanged_threads_go_to_the_model_first(tmp_path, snap, good, monkeypatch):
    calls: list[list[int]] = []
    _fake_reader(monkeypatch, good, calls)
    sweep.read_with_model(snap, NOW, tmp_path, CACHE,
                          policy=_policy(skip_model=["release"], read_order="least_recently_updated"))
    assert calls == [[102, 101, 104, 103, 106]]
    report = sweep.read_with_model(snap, NOW, tmp_path / "b", CACHE, policy=_policy(skip_model=["release"]))
    assert [o.number for o in report.outcomes] == [t["number"] for t in snap["threads"]]  # digest keeps snapshot order


def _promised_eta():
    """Asked on 1 November, the contributor promises 25 November, the maintainer says thanks on 3 November."""
    def author(login, maintainer):
        return {"login": login, "association": "MEMBER" if maintainer else "NONE", "maintainer": maintainer}

    def post(i, day, text, maintainer):
        return {"id": i, "created_at": f"2026-11-{day:02}T09:00:00Z", "body": text,
                "author": author("maintainer-ana" if maintainer else "contributor-kai", maintainer)}

    thread = {
        "number": 900, "title": "Add an export option", "is_pr": False, "body": "Please add an export option.",
        "author": author("contributor-kai", False), "created_at": "2026-10-20T09:00:00Z",
        "updated_at": "2026-11-03T09:00:00Z", "labels": ["status:awaiting-contributor"], "linked_prs": [],
        "comments": [post(1, 1, "Could you send a pull request?", True),
                     post(2, 2, "Yes, I will have it ready by 2026-11-25.", False), post(3, 3, "Thanks", True)]}
    state = ThreadState(number=900, kind="enhancement", waiting_on="contributor", open_request_by="maintainer",
                        open_request_at=datetime(2026, 11, 1, 9, tzinfo=UTC),
                        open_request_quote="Could you send a pull request?", agreed_eta=date(2026, 11, 25),
                        agreed_eta_quote="I will have it ready by 2026-11-25", confidence=0.9)
    return {"repo": "o/r", "latest_release": None, "threads": [thread]}, verify(state, thread)


@pytest.mark.parametrize("day, action", [(12, NO_ACTION), (20, NO_ACTION), (26, FOLLOW_UP_DUE)])
def test_a_labelled_thread_is_read_before_a_follow_up_so_a_promised_date_is_kept(tmp_path, monkeypatch, day, action):
    """The label alone says follow up from 10 November, 15 days before the date the contributor promised."""
    snap, checked = _promised_eta()
    assert not checked.rejected
    now, policy = datetime(2026, 11, day, 9, tzinfo=UTC), _policy()
    unread = ReadReport(outcomes=[ReadOutcome(900, source=coverage.LABEL)], session_id="s")
    [(_, label_only)] = sweep.decide_all(snap, unread, now, policy)
    assert label_only.action == FOLLOW_UP_DUE  # what a sweep without the reading would say
    calls: list[list[int]] = []
    _fake_reader(monkeypatch, {900: ReadOutcome(900, checked=checked, source="output_type")}, calls)
    report = sweep.read_with_model(snap, now, tmp_path, CACHE, policy=policy)
    [(_, decision)] = sweep.decide_all(snap, report, now, policy)
    assert calls == [[900]] and decision.action == action and decision.source == coverage.LABEL


def test_a_labelled_thread_inside_its_window_is_not_read(tmp_path, monkeypatch):
    snap, _ = _promised_eta()
    calls: list[list[int]] = []
    _fake_reader(monkeypatch, {}, calls)
    report = sweep.read_with_model(snap, datetime(2026, 11, 5, 9, tzinfo=UTC), tmp_path, CACHE, policy=_policy())
    assert calls == [] and [o.source for o in report.outcomes] == [coverage.LABEL]


def test_without_a_usable_reading_the_label_still_decides(tmp_path, monkeypatch):
    """Known limit (ADR 0021): the reader failed, so the follow-up rests on the label and may precede a promise."""
    snap, _ = _promised_eta()
    _fake_reader(monkeypatch, {900: ReadOutcome(900, error="provider_error")}, [])
    now = datetime(2026, 11, 12, 9, tzinfo=UTC)
    report = sweep.read_with_model(snap, now, tmp_path, CACHE, policy=_policy())
    rows = sweep.decide_all(snap, report, now, _policy())
    assert rows[0][1].action == FOLLOW_UP_DUE and rows[0][1].source == coverage.LABEL
    assert coverage.coverage(rows)["parts"]["decided_by_label"] == 1


def test_empty_skip_list_and_snapshot_order_restore_the_old_sweep(tmp_path, snap, good, monkeypatch):
    calls: list[list[int]] = []
    _fake_reader(monkeypatch, good, calls)
    sweep.read_with_model(snap, NOW, tmp_path, CACHE, policy=_policy(skip_model=[], read_order="snapshot"))
    assert calls == [[t["number"] for t in snap["threads"]]]


def test_a_cached_reading_is_still_used_for_a_thread_the_rules_could_decide(tmp_path, snap, good, monkeypatch):
    calls: list[list[int]] = []
    _fake_reader(monkeypatch, good, calls)
    sweep.read_with_model(snap, NOW, tmp_path, CACHE, policy=_policy(skip_model=[]))
    second = sweep.read_with_model(snap, NOW, tmp_path, CACHE, policy=_policy(skip_model=["release", "label"]))
    assert len(calls) == 1 and {o.source for o in second.outcomes} == {"cache"}


def test_unknown_names_fail_loudly(snap):
    with pytest.raises(ValueError):
        coverage.read_order(snap["threads"], [101], "newest")
    with pytest.raises(ValueError):
        coverage.split(snap, _policy(skip_model=["model"]), [101], NOW)
    with pytest.raises(ValueError):
        coverage.split(snap, _policy(read_before=["FOLLOW_UP"]), [101], NOW)


def test_an_unread_unlabelled_thread_with_a_released_fix_is_still_ready_to_verify(snap):
    """Before ADR 0021 an unread thread got no decision even when the fix was in the release."""
    policy = _policy()
    policy["labels"] = {**policy["labels"], "label_first": False}
    report = ReadReport(outcomes=[ReadOutcome(105, source=coverage.RELEASE)], session_id="s")
    [(_, decision)] = sweep.decide_all(snap, report, NOW, policy)
    assert decision is not None and decision.action == READY_TO_VERIFY


def _rows():
    def ok(n, source):
        return ReadOutcome(n, checked=Checked(ThreadState(number=n, kind="other", waiting_on="maintainer",
                                                          confidence=0.9)), source=source)

    rejected = ReadOutcome(4, checked=Checked(ThreadState(number=4, kind="other", waiting_on="maintainer",
                                                          confidence=0.9), ["eta_not_found"]), source="output_type")
    def by_label(n):
        return Decision(n, FOLLOW_UP_DUE, "request_unanswered", source=coverage.LABEL)

    released = Decision(5, READY_TO_VERIFY, FIX_RELEASED)
    unclear = Decision(4, NO_ACTION, "unclear")  # what the rules make of a rejected reading
    return [(ok(1, "output_type"), Decision(1, NO_ACTION, "nothing_pending")), (ok(2, "cache"), unclear),
            (ReadOutcome(3, source=coverage.LABEL), by_label(3)), (ReadOutcome(5, source=coverage.RELEASE), released),
            (rejected, unclear), (ReadOutcome(6, error="provider_error"), None),
            (ReadOutcome(7, error="budget_stopped"), None), (ReadOutcome(8, error="invalid_output"), by_label(8))]


def test_coverage_names_every_part_and_counts_each_thread_once():
    cov = coverage.coverage(_rows())
    assert cov["parts"] == {"new_readings": 1, "cached_readings": 1, "decided_by_label": 2,
                            "decided_by_release": 1, "decided_by_pr_activity": 0, "guard_rejected": 1,
                            "read_failed": 1, "not_reached": 1, "not_read": 0}
    assert cov["open_threads"] == 8 and cov["covered"] == 5 and cov["share"] == 0.625
    assert sum(cov["parts"].values()) == cov["open_threads"]


def test_metrics_json_carries_the_coverage_share():
    start = datetime(2026, 12, 16, tzinfo=UTC)
    digest = {"threads": 8, "counts": {}, "read_failed": 3, "stopped": None}
    rows = _rows()
    metrics = measure.build(repo="o/r", mode="live", started=start, finished=start, digest=digest,
                            outcomes=[o for o, _ in rows], reading=None, requests=None,
                            limits={"max_minutes": 20, "usd_max_per_sweep": 1.0}, rows=rows)
    assert metrics["coverage"]["share"] == 0.625
    assert "number" not in json.dumps(metrics["coverage"])  # counts only
