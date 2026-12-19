"""ADR 0019: the follow-up time comes from a quoted maintainer post, and a mapped status label decides first.

(a) The reader quotes the follow-up; the guard finds the maintainer post holding it and takes its time.
(b) In a sweep, a thread with exactly one mapped status label takes `waiting_on` from the label, marked
    `source: label` in the digest.
(c) `followthrough agree` stays blind: the reader never sees status labels, and the label path is not used.
"""

from __future__ import annotations

import copy
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from followthrough import agents, agreement, config, digest, labels, readings, sweep
from followthrough.agents import ReadOutcome, ReadReport
from followthrough.rules import FOLLOW_UP_DUE, MAINTAINER_REPLY_PENDING, NO_ACTION, TAKEOVER_ALLOWED
from followthrough.state import Checked, ThreadState, parse_ts, verify

ROOT = Path(__file__).resolve().parents[1]
SNAP = json.loads((ROOT / "fixtures" / "sandbox-repo.json").read_text(encoding="utf-8"))
GOLD = {s["number"]: s for s in json.loads((ROOT / "fixtures" / "sandbox-states.json").read_text(encoding="utf-8"))["states"]}
THREADS = {t["number"]: t for t in SNAP["threads"]}
POLICY = config.load("policy")
NOW = parse_ts(SNAP["fixture"]["now"])
FOLLOW_UP = THREADS[103]["comments"][1]          # the maintainer's reminder in the sandbox fixture
REQUEST = THREADS[103]["comments"][0]            # the maintainer's first request


def _quote(post, n=40):
    return post["body"][:n]


def _reading(number, **changes):
    return ThreadState.model_validate({**GOLD[number], **changes})


# (a) follow-up time from the quote ------------------------------------------------------------------------

def test_quoted_follow_up_gets_its_time_from_the_post_not_from_the_model():
    wrong_time = "2026-11-10T11:00:01Z"   # the model's copy of created_at is off by a second
    state = _reading(103, last_follow_up_quote=_quote(FOLLOW_UP), last_follow_up_at=wrong_time)
    checked = verify(state, THREADS[103])
    assert checked.problems == []
    assert checked.state.last_follow_up_at == parse_ts(FOLLOW_UP["created_at"])


def test_quoted_follow_up_without_a_time_is_accepted_and_dated():
    state = _reading(103, last_follow_up_quote=_quote(FOLLOW_UP), last_follow_up_at=None)
    checked = verify(state, THREADS[103])
    assert checked.problems == [] and checked.state.last_follow_up_at == parse_ts(FOLLOW_UP["created_at"])


def test_follow_up_quote_not_in_any_post_is_rejected():
    state = _reading(103, last_follow_up_quote="We will merge this on Friday.", last_follow_up_at=None)
    checked = verify(state, THREADS[103])
    assert checked.problems == ["follow_up_quote_not_found"] and checked.state.waiting_on == "unclear"


def test_follow_up_quote_from_a_contributor_post_is_rejected():
    opening = THREADS[103]["body"]
    state = _reading(103, last_follow_up_quote=opening[:30], last_follow_up_at=None)
    assert verify(state, THREADS[103]).problems == ["follow_up_not_maintainer"]


def test_reading_without_the_quote_still_uses_the_time_check():
    """Cached readings written before ADR 0019 have no quote field; they are read and checked as before."""
    cached = {k: v for k, v in GOLD[103].items() if k != "last_follow_up_quote"}
    assert verify(ThreadState.model_validate(cached), THREADS[103]).problems == []
    wrong = ThreadState.model_validate({**cached, "last_follow_up_at": "2026-11-10T11:00:01Z"})
    assert verify(wrong, THREADS[103]).problems == ["follow_up_time_not_found"]


def test_cache_entry_without_the_quote_field_is_reused(tmp_path):
    cfg = {"cache_dir": "cache", "enabled": True}
    cache = readings.ReadingCache(tmp_path, SNAP["repo"], cfg)
    cache.update(SNAP["threads"], [ReadOutcome(103, checked=verify(_reading(103), THREADS[103]), source="model")])
    entry = cache.entries["103"]
    entry["state"].pop("last_follow_up_quote", None)   # shape of a cache file from before ADR 0019
    cache.save()
    to_read, reused = readings.ReadingCache(tmp_path, SNAP["repo"], cfg).split([THREADS[103]])
    assert to_read == [] and reused[0].checked.problems == []


def test_quoted_follow_up_drives_take_over():
    from followthrough.rules import decide
    state = verify(_reading(103, last_follow_up_quote=_quote(FOLLOW_UP), last_follow_up_at=None), THREADS[103]).state
    assert decide(state, THREADS[103], NOW, POLICY).action == TAKEOVER_ALLOWED


def test_submit_reading_takes_the_quote_and_null_strings_become_none():
    captured: dict[int, dict] = {}
    submit = agents.make_submit_reading(captured)
    fn = getattr(submit, "__wrapped__", submit)
    fn(number=103, kind="defect", waiting_on="contributor", confidence=0.8,
       last_follow_up_quote=_quote(FOLLOW_UP), agreed_eta="null", linked_pr=None)
    state = agents._from_tool(captured[103])
    assert state is not None and state.agreed_eta is None and state.last_follow_up_quote == _quote(FOLLOW_UP)


def test_prompts_ask_for_the_follow_up_quote_not_its_time():
    prompts = config.load("prompts")["reader"]
    assert "last_follow_up_quote" in prompts["instructions"] and "last_follow_up_quote" in prompts["message"]
    assert "last_follow_up_at" not in prompts["message"]


# (b) label first in the sweep -----------------------------------------------------------------------------

def _labelled(thread, label):
    return {**copy.deepcopy(thread), "labels": [label]}


def _mapped(who):
    return next(label for label, value in POLICY["labels"]["waiting_on"].items() if value == who)


def test_waiting_on_comes_from_exactly_one_mapped_status_label():
    thread = THREADS[101]
    assert labels.waiting_on(_labelled(thread, _mapped("maintainer")), POLICY) == "maintainer"
    two = {**thread, "labels": [_mapped("maintainer"), _mapped("contributor")]}
    assert labels.waiting_on(two, POLICY) is None
    assert labels.waiting_on({**thread, "labels": ["status:unmapped-here"]}, POLICY) is None


def test_label_switch_is_read_from_config():
    off = {**POLICY, "labels": {**POLICY["labels"], "label_first": False}}
    assert labels.waiting_on(_labelled(THREADS[101], _mapped("maintainer")), off) is None


def _rows(snapshot, outcomes):
    return sweep.decide_all(snapshot, ReadReport(outcomes=outcomes, session_id="t"), NOW, POLICY)


def test_label_decides_when_the_reading_failed_and_is_marked_in_the_digest():
    thread = _labelled(THREADS[101], _mapped("contributor"))   # maintainer request unanswered since 2026-11-02
    snapshot = {**SNAP, "threads": [thread]}
    rows = _rows(snapshot, [ReadOutcome(101, error="provider_error")])
    decision = rows[0][1]
    assert decision is not None and decision.action == FOLLOW_UP_DUE and decision.source == "label"
    built = digest.build(SNAP["repo"], NOW, "fixture", "states", rows)
    item = built["items"][0]
    assert item["source"] == "label" and item["waiting_on"] == "contributor" and built["read_failed"] == 0
    for lang in ("en", "ms"):
        assert config.t("digest.from_label", lang) in digest.line(item, lang)


def test_label_wins_over_a_reading_that_says_the_other_side():
    thread = _labelled(THREADS[104], _mapped("contributor"))
    snapshot = {**SNAP, "threads": [thread]}
    reading = verify(_reading(104), thread)          # the reader says the maintainer owes a reply
    assert reading.state.waiting_on == "maintainer"
    row = _rows(snapshot, [ReadOutcome(104, checked=reading, source="model")])[0]
    assert row[1].source == "label" and row[1].action != MAINTAINER_REPLY_PENDING


def test_label_keeps_the_dates_of_a_reading_that_agrees():
    thread = _labelled(THREADS[103], _mapped("contributor"))
    snapshot = {**SNAP, "threads": [thread]}
    reading = verify(_reading(103), thread)
    decision = _rows(snapshot, [ReadOutcome(103, checked=reading, source="model")])[0][1]
    assert (decision.action, decision.source) == (TAKEOVER_ALLOWED, "label")


def test_maintainer_label_reports_a_waiting_contributor():
    thread = _labelled(THREADS[104], _mapped("maintainer"))
    decision = _rows({**SNAP, "threads": [thread]}, [ReadOutcome(104, error="invalid_output")])[0][1]
    assert decision.source == "label" and decision.action in (MAINTAINER_REPLY_PENDING, NO_ACTION)


def test_unlabelled_threads_keep_the_reading_and_say_so():
    built = digest.build(SNAP["repo"], NOW, "fixture", "states",
                         sweep.decide_all(SNAP, sweep.read_with_states(SNAP, {"states": list(GOLD.values())}),
                                          NOW, POLICY))
    unlabelled = [i for i in built["items"] if labels.waiting_on(THREADS[i["number"]], POLICY) is None]
    assert unlabelled and {i["source"] for i in unlabelled} <= {"reading", None}
    assert all(config.t("digest.from_label", "en") not in digest.line(i, "en") for i in unlabelled)
    released = next(i for i in built["items"] if i["number"] == 105)   # the fixture's one mapped label
    assert (released["action"], released["source"]) == ("READY_TO_VERIFY", "label")


# (c) agree stays blind ------------------------------------------------------------------------------------

def test_agree_scores_the_reading_never_the_label(tmp_path, monkeypatch):
    """The label path must not reach `agree`: if it did, every issue would agree with its own label."""
    expected_label = _mapped("maintainer")
    threads = [{**copy.deepcopy(THREADS[101]), "number": n, "is_pr": False, "labels": [expected_label]}
               for n in (2, 4)]
    path = tmp_path / "snap.json"
    path.write_text(json.dumps({**SNAP, "taken_at": "2026-11-18T00:00:00Z", "threads": threads}))
    seen: dict[str, list] = {}

    def fake_read(snapshot, numbers, **kwargs):
        seen["labels"] = [label for t in snapshot["threads"] for label in t.get("labels", [])]
        outcomes = [ReadOutcome(n, checked=Checked(ThreadState(number=n, kind="defect", waiting_on="contributor",
                                                               confidence=0.9)), source="model") for n in numbers]
        return ReadReport(outcomes=outcomes, session_id="s")

    def must_not_run(*args, **kwargs):
        raise AssertionError("label path used inside agree")

    monkeypatch.setattr(agents, "read_threads", fake_read)
    monkeypatch.setattr(labels, "waiting_on", must_not_run)
    monkeypatch.setattr(sweep, "decide_all", must_not_run)
    out = tmp_path / "out"
    assert agreement.run(which="test", snapshot_path=path, now=datetime(2026, 11, 18, tzinfo=UTC),
                         out_dir=out, root=tmp_path, lang="en") == 0
    assert seen["labels"] == []
    written = json.loads(next(out.glob("*/agreement-test.json")).read_text())
    assert (written["n"], written["agree_guarded"]) == (2, 0)


@pytest.mark.parametrize("label", sorted(POLICY["labels"]["waiting_on"]))
def test_agreement_and_sweep_share_one_label_reading(label):
    thread = {**THREADS[101], "number": 7, "is_pr": False, "labels": [label]}
    found = agreement.labelled({"threads": [thread]}, POLICY["labels"]["waiting_on"],
                               POLICY["labels"]["status_prefix"])
    assert found == {7: labels.waiting_on(thread, POLICY)}


def test_label_first_effect_script_counts_both_ways_without_thread_text(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("effect", ROOT / "scripts" / "label_first_effect.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    thread = _labelled(THREADS[101], _mapped("contributor"))
    snapshot = {**SNAP, "taken_at": SNAP["fixture"]["now"], "threads": [thread, THREADS[102]]}
    out = module.effect(snapshot, tmp_path)               # empty cache: nothing was read
    assert (out["open_threads"], out["cached_readings"]) == (2, 0)
    assert out["label_first_false"]["read_failed"] == 2
    assert out["label_first_true"]["read_failed"] == 1 and out["label_first_true"]["source"]["label"] == 1
    assert thread["title"] not in json.dumps(out)
