import itertools

import pytest
from pydantic import ValidationError

from hallmarked.judging import (
    REASON_AGREE, REASON_CRITICAL, REASON_NO_MATCH, REASON_NO_PAIR, REASON_NO_SECOND,
    REASON_SECOND_FAILED, REASON_SECOND_SETTLES, assign_judges, decide, needs_second_opinion,
    pick_second_opinion)
from hallmarked.roster import Roster, WorkerSpec, check_roster


def spec(i, p, m):
    return WorkerSpec(id=i, provider=p, model=m)


def roster(workers, judges=None):
    return Roster(workers=[spec(*w) for w in workers],
                  judges=[spec(*j) for j in judges or []])


U, R, N = "uphold", "reject", "unsure"


@pytest.mark.parametrize("sev,a,b,c,want", [
    ("major", U, U, None, ("upheld_by_judges", REASON_AGREE)),
    ("major", R, R, None, ("rejected_by_judges", REASON_AGREE)),
    ("major", U, U, R, ("upheld_by_judges", REASON_AGREE)),
    ("major", N, N, U, ("disputed", REASON_NO_MATCH)),
    ("major", N, N, None, ("disputed", REASON_SECOND_FAILED)),
    ("major", U, R, U, ("upheld_by_judges", REASON_SECOND_SETTLES)),
    ("major", U, R, R, ("rejected_by_judges", REASON_SECOND_SETTLES)),
    ("major", R, U, U, ("upheld_by_judges", REASON_SECOND_SETTLES)),
    ("major", U, R, N, ("disputed", REASON_NO_MATCH)),
    ("major", U, R, None, ("disputed", REASON_SECOND_FAILED)),
    ("major", U, N, U, ("upheld_by_judges", REASON_SECOND_SETTLES)),
    ("major", None, R, R, ("rejected_by_judges", REASON_SECOND_SETTLES)),
    ("major", None, None, U, ("disputed", REASON_NO_MATCH)),
    ("major", U, None, None, ("disputed", REASON_SECOND_FAILED)),
    ("critical", U, U, None, ("upheld_by_judges", REASON_AGREE)),
    ("critical", R, R, R, ("rejected_by_judges", REASON_AGREE)),
    ("critical", U, U, R, ("disputed", REASON_CRITICAL)),
    ("critical", U, R, U, ("disputed", REASON_CRITICAL)),
    ("critical", U, N, U, ("disputed", REASON_CRITICAL)),
    ("critical", U, R, N, ("disputed", REASON_NO_MATCH)),
    ("critical", U, R, None, ("disputed", REASON_SECOND_FAILED)),
])
def test_decide_table(sev, a, b, c, want):
    assert decide(sev, a, b, c) == want


def test_decide_unsure_equals_none_for_agreement():
    for sev in ("major", "critical"):
        for a, b, c in itertools.product([U, R, N, None], repeat=3):
            a2, b2, c2 = (N if x is None else x for x in (a, b, c))
            o1, _ = decide(sev, a, b, c)
            o2, _ = decide(sev, a2, b2, c2)
            assert o1 == o2 or (c is None and c2 == N)


@pytest.mark.parametrize("sev", ["major", "critical"])
@pytest.mark.parametrize("a,b,want", [
    (U, U, False), (R, R, False), (U, R, True), (N, N, True), (None, None, True),
    (U, N, True), (None, R, True)])
def test_needs_second_opinion(sev, a, b, want):
    assert needs_second_opinion(sev, a, b) is want


def test_reason_constants_fixed_strings():
    assert REASON_AGREE == "judges agree"
    assert REASON_SECOND_SETTLES == "second opinion settles"
    assert REASON_NO_MATCH == "no two votes match"
    assert REASON_SECOND_FAILED == "second opinion failed"
    assert REASON_CRITICAL == "critical and not unanimous"
    assert REASON_NO_PAIR == "no eligible judge pair"
    assert REASON_NO_SECOND == "no eligible second opinion"


def test_assign_skips_same_model_judge_and_normalises():
    js = [spec("j1", "openai", "openai/GPT-4"), spec("j2", "anthropic", "claude"),
          spec("j3", "gemini", "gem")]
    pair = assign_judges("gpt-4", js)
    assert pair is not None and [j.id for j in pair] == ["j2", "j3"]


def test_assign_first_two_in_roster_order():
    js = [spec("j1", "a", "m1"), spec("j2", "b", "m2"), spec("j3", "c", "m3")]
    assert [j.id for j in assign_judges("w", js)] == ["j1", "j2"]


def test_assign_refuses_same_provider_pair():
    js = [spec("j1", "a", "m1"), spec("j2", "a", "m2")]
    assert assign_judges("w", js) is None


def test_assign_skips_to_different_provider_for_second():
    js = [spec("j1", "a", "m1"), spec("j2", "a", "m2"), spec("j3", "b", "m3")]
    assert [j.id for j in assign_judges("w", js)] == ["j1", "j3"]


def test_assign_none_when_fewer_than_two_eligible():
    assert assign_judges("w", []) is None
    assert assign_judges("m1", [spec("j1", "a", "m1"), spec("j2", "b", "m2")]) is None


def test_pick_second_opinion_never_judge_or_writer_model():
    pair = (spec("j1", "a", "m1"), spec("j2", "b", "m2"))
    pool = [spec("j1", "a", "m1"), spec("j2", "b", "m2"), spec("w1", "c", "openai/M3"),
            spec("w2", "d", "m4")]
    assert pick_second_opinion("m3", pair, pool).id == "w2"
    assert pick_second_opinion("m5", pair, pool).id == "w1"
    assert pick_second_opinion("m3", pair, pool[:3]) is None
    assert pick_second_opinion("m3", pair, []) is None


def test_pick_second_opinion_same_model_other_provider_excluded():
    pair = (spec("j1", "a", "m1"), spec("j2", "b", "m2"))
    pool = [spec("x", "c", "x/m1"), spec("y", "c", "m9")]
    assert pick_second_opinion("w", pair, pool).id == "y"


def test_roster_judges_default_empty_and_valid():
    r = roster([("a", "openai", "m1"), ("b", "anthropic", "m2")])
    assert r.judges == [] and check_roster(r, allow_echo=False).ok


def test_judge_ids_unique_across_workers_and_judges():
    with pytest.raises(ValidationError):
        roster([("a", "openai", "m1"), ("b", "anthropic", "m2")], [("a", "gemini", "m3"), ("j", "x", "m4")])
    with pytest.raises(ValidationError):
        roster([("a", "openai", "m1")], [("j", "gemini", "m3"), ("j", "x", "m4")])


W = [("a", "openai", "m1"), ("b", "anthropic", "m2")]


def test_check_roster_judges_ok():
    v = check_roster(roster(W, [("j1", "openai", "m3"), ("j2", "gemini", "m4")]), allow_echo=False)
    assert v.ok and v.reasons == []


def test_check_roster_one_judge_not_ok():
    v = check_roster(roster(W, [("j1", "openai", "m3")]), allow_echo=False)
    assert not v.ok and any("judge" in x for x in v.reasons)


def test_check_roster_judges_same_provider_not_ok():
    v = check_roster(roster(W, [("j1", "openai", "m3"), ("j2", "openai", "m4")]), allow_echo=False)
    assert not v.ok and any("judge" in x for x in v.reasons)


def test_check_roster_echo_judges_need_flag_and_echo_workers():
    echo_w = [("a", "echo", "e1"), ("b", "echo", "e2")]
    echo_j = [("j1", "echo", "e3"), ("j2", "echo", "e4")]
    r = roster(echo_w, echo_j)
    assert not check_roster(r, allow_echo=False).ok
    v = check_roster(r, allow_echo=True)
    assert v.ok and v.offline


def test_check_roster_echo_judges_with_live_workers_rejected():
    r = roster(W, [("j1", "echo", "e3"), ("j2", "echo", "e4")])
    for allow in (False, True):
        v = check_roster(r, allow_echo=allow)
        assert not v.ok and any("mixed" in x for x in v.reasons)


def test_check_roster_live_judges_with_echo_workers_rejected():
    r = roster([("a", "echo", "e1"), ("b", "echo", "e2")], [("j1", "openai", "m3"), ("j2", "gemini", "m4")])
    v = check_roster(r, allow_echo=True)
    assert not v.ok and any("mixed" in x for x in v.reasons)


def test_check_roster_echo_judges_mixed_with_live_judge_rejected():
    r = roster([("a", "echo", "e1"), ("b", "echo", "e2")], [("j1", "echo", "e3"), ("j2", "openai", "m4")])
    assert not check_roster(r, allow_echo=True).ok


def test_assign_offline_same_provider_pair_with_flag():
    js = [spec("j1", "echo", "echo-j1"), spec("j2", "echo", "echo-j2")]
    assert assign_judges("echo-a", js) is None
    pair = assign_judges("echo-a", js, allow_same_provider=True)
    assert pair is not None and [j.id for j in pair] == ["j1", "j2"]


def test_assign_live_same_provider_still_refused_by_default():
    js = [spec("j1", "a", "m1"), spec("j2", "a", "m2")]
    assert assign_judges("w", js) is None


def test_assign_same_model_judges_refused_in_all_modes():
    js = [spec("j1", "a", "m1"), spec("j2", "b", "openai/M1")]
    assert assign_judges("w", js) is None
    assert assign_judges("w", js, allow_same_provider=True) is None
    js = [spec("j1", "echo", "e"), spec("j2", "echo", "e"), spec("j3", "echo", "e3")]
    assert [j.id for j in assign_judges("w", js, allow_same_provider=True)] == ["j1", "j3"]


def test_check_roster_judges_sharing_one_model_not_ok():
    v = check_roster(roster(W, [("j1", "openai", "openai/m3"), ("j2", "openrouter", "M3")]), allow_echo=False)
    assert not v.ok and any("two different judge models" in x for x in v.reasons)


def test_check_roster_offline_judges_sharing_one_model_not_ok():
    r = roster([("a", "echo", "e1"), ("b", "echo", "e2")], [("j1", "echo", "e"), ("j2", "echo", "e")])
    v = check_roster(r, allow_echo=True)
    assert not v.ok and any("two different judge models" in x for x in v.reasons)


def test_decide_severity_case_insensitive():
    assert decide("Critical", U, U, R) == ("disputed", REASON_CRITICAL)
    assert decide("CRITICAL", U, R, U) == ("disputed", REASON_CRITICAL)


@pytest.mark.parametrize("sev", ["major", "minor", "nit"])
def test_no_second_opinion_needed_means_not_disputed(sev):
    for a, b in itertools.product([U, R, N, None], repeat=2):
        if not needs_second_opinion(sev, a, b):
            assert decide(sev, a, b, None)[0] != "disputed"
