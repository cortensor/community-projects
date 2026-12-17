from firstbad.bisect import as_yes_no, search
from firstbad.pypi import Release
from firstbad.report import answer_rows
from firstbad.verdict import Status, Verdict

B, G, C = Status.BUG, Status.OK, Status.CANT_RUN


def run(pattern, **kw):
    releases = [Release(f"1.{i}", "", None, False) for i in range(len(pattern))]
    calls = []

    def check(r):
        calls.append(r.version)
        return Verdict(r.version, pattern[int(r.version.split(".")[1])], "x")

    return search("pkg", releases, check, **kw), calls


def test_broke_and_fixed():
    res, calls = run([G, G, G, B, B, B, B, G, G, G])
    assert res.broke_in == "1.3" and res.fixed_in == "1.7"
    assert res.still_broken is False
    assert res.affected_specifier() == ">=1.3,<1.7"
    assert len(calls) < 10


def test_still_broken():
    res, _ = run([G] * 12 + [B] * 8)
    assert res.still_broken is True
    assert res.broke_in == "1.12" and res.fixed is None
    assert "Pin below 1.12" in res.pin_advice()


def test_cant_run_releases_are_stepped_around():
    res, _ = run([C, G, G, C, C, B, B, B])
    assert res.broke.after == "1.5"
    assert res.broke.before == "1.2"
    assert res.broke.untestable_between == ["1.3", "1.4"]
    assert not res.broke.exact


def test_present_since_oldest_runnable():
    res, _ = run([C, C, B, B, B, G])
    assert res.present_since_oldest == "1.2"
    assert res.fixed_in == "1.5"
    assert res.affected_specifier() == ">=1.2,<1.5"


def test_window_in_the_middle_found_by_scan():
    res, _ = run([G] * 10 + [B] * 6 + [G] * 12)
    assert res.bug_found
    assert res.broke_in == "1.10" and res.fixed_in == "1.16"


def test_known_bad_used_and_reported():
    res, _ = run([G] * 6 + [B] + [G] * 6, known_bad="1.6")
    assert res.broke_in == "1.6" and res.fixed_in == "1.7"
    res, _ = run([G] * 8, known_bad="1.3")
    assert not res.bug_found
    assert any("did not reproduce on 1.3" in n for n in res.notes)


def test_nothing_runs():
    res, _ = run([C, C, C])
    assert res.latest is None and not res.bug_found


def test_latest_cant_run_uses_newest_runnable():
    res, _ = run([B, B, G, C, C])
    assert res.latest.version == "1.2"
    assert res.fixed_in == "1.2"


def test_yes_no_oracle_gets_cant_run_wrong():
    pattern = [C, B, B, G, G, C]
    releases = [Release(f"1.{i}", "", None, False) for i in range(len(pattern))]

    def check(r):
        return Verdict(r.version, pattern[int(r.version.split(".")[1])], "x")

    ours = search("pkg", releases, check)
    naive = search("pkg", releases, as_yes_no(check))
    assert ours.still_broken is False and naive.still_broken is True
    assert ours.present_since_oldest == "1.1" and naive.present_since_oldest == "1.0"


def test_budget_limit_noted():
    res, calls = run([G] * 30 + [B] * 30, max_checks=3)
    assert len(calls) == 3
    assert any("limit" in n for n in res.notes)


def test_bug_seen_before_the_limit_is_not_lost():
    # Newer and older releases can't run; the limit hits while looking for the oldest.
    res, _ = run([C] * 20 + [B] + [C] * 5, known_bad="1.20", max_checks=10)
    assert res.bug_found
    assert res.still_broken is None  # the newest releases gave no result
    rows = dict(answer_rows(res))
    assert "Answer" not in rows
    assert "1.20" in rows["Broke in"] and "not found" in rows["Broke in"]
    assert rows["Fixed in"] == "not found"


def test_limit_while_narrowing_keeps_the_latest_result():
    res, _ = run([B] * 30 + [G] * 30, max_checks=3)
    assert res.bug_found and res.still_broken is False and res.fixed is None
    assert dict(answer_rows(res))["Fixed in"] == "not found"
    assert "Upgrade to 1.59" in res.pin_advice()


def test_model_test_that_never_passes_is_unconfirmed():
    res, _ = run([B] * 6)
    assert res.still_broken is True  # your own test is trusted
    res.needs_ok = True
    assert res.unconfirmed and res.still_broken is None and res.affected_specifier() is None
    assert dict(answer_rows(res))["Answer"].startswith("Unconfirmed")
    res, _ = run([B, B, G])
    res.needs_ok = True
    assert not res.unconfirmed and res.fixed_in == "1.2"
