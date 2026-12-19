"""The offline demo, run once for real: two processes over A2A, a stand-in model that fails
half its requests, and a SIGKILL of the office in the middle."""

from __future__ import annotations

import sqlite3

import pytest

from examples.farmhand import demo

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def played(tmp_path_factory):
    return demo.run(tmp_path_factory.mktemp("farm-demo"), quiet=True)


def test_the_demo_passes_its_own_checks(played):
    result = played.result
    assert played.code == 0 and result["ok"]
    assert (result["sent"], result["should"], result["lost"], result["wrong"], result["extra"]) == (9, 7, 0, 0, 0)
    assert result["ledger_rows"] == 12


def test_the_office_was_killed_mid_work_and_no_saved_turn_ran_again(played):
    result = played.result
    assert result["kills"] == 1 and result["unfinished_at_kill"] >= 1
    assert result["saved_at_kill"] >= 1 and result["repeated_after_kill"] == 0


def test_staff_are_told_what_happened_to_each_report(played):
    replies = played.result["replies"]
    assert replies["tg:11:1"] == "recorded: 2 birds died in pen 1; 58 crates collected in pen 1"
    assert replies["tg:11:4"].startswith("recorded: 12 birds died in pen 3")
    assert replies["tg:12:4"] == "the owner checked this report and did not accept it. Nothing was recorded"
    assert replies["tg:11:5"] == "I found no farm report in this message. Nothing was recorded"


def test_the_stand_in_failed_requests_and_turns_were_tried_again(played):
    result = played.result
    assert result["requests"]["failed"] > 0
    # 9 first readings and 8 second ones make 17 answers. The office works on two reports at
    # once, so when it is killed up to two turns may have answered without being saved yet,
    # and those answer again afterwards (seen once, on 2026-12-19). A saved turn never does.
    assert 17 <= result["turns"]["ok"] <= 19 and result["repeated_after_kill"] == 0
    assert result["turns"]["attempted"] > result["turns"]["ok"]


LEDGER_COLUMNS = "(job_key, seq, day, kind, pen, quantity, reading, recorded_at)"


@pytest.mark.parametrize(
    ("change", "field"),
    [
        (f"INSERT INTO farm_ledger {LEDGER_COLUMNS} VALUES ('tg:99:1', 0, '2026-12-18', 'feed', NULL, 3, 'agree', 0)", "extra"),
        (f"INSERT INTO farm_ledger {LEDGER_COLUMNS} VALUES ('tg:12:4', 0, '2026-12-18', 'feed', NULL, 3, 'agree', 0)", "extra"),
        ("DELETE FROM farm_ledger WHERE job_key = 'tg:11:1'", "lost"),
        ("UPDATE farm_ledger SET quantity = quantity + 1 WHERE job_key = 'tg:11:1' AND seq = 0", "wrong"),
        (f"INSERT INTO farm_ledger {LEDGER_COLUMNS} VALUES ('tg:11:1', 2, '2026-12-18', 'mortality', 1, 2, 'agree', 0)", "wrong"),
    ],
    ids=["a row nobody sent", "a row for the denied report", "a report missing", "a number changed", "an event twice"],
)
def test_the_verdict_fails_when_the_ledger_is_not_what_was_sent(played, tmp_path, change, field):
    """The demo's PASS is computed from the ledger, so a ledger that is off by one row
    must not pass."""
    copy = tmp_path / "office.db"
    source, target = sqlite3.connect(played.out / "office.db"), sqlite3.connect(copy)
    with target:
        source.backup(target)
    source.close()
    assert demo.verdict(copy, played.sent)["ok"]
    with target:
        target.execute(change)
    target.close()
    verdict = demo.verdict(copy, played.sent)
    assert not verdict["ok"] and verdict[field] == 1


def _copy_of(played, tmp_path):
    copy = tmp_path / "office.db"
    source, target = sqlite3.connect(played.out / "office.db"), sqlite3.connect(copy)
    with target:
        source.backup(target)
    source.close()
    return copy, target


def test_what_the_owner_was_asked_is_counted_from_the_store(played):
    assert played.result["owner"] == {"asked": 2, "approved_recorded": 1, "denied_not_recorded": 1, "ok": True}


@pytest.mark.parametrize(
    "change",
    [
        "DELETE FROM approvals WHERE job_key = 'tg:11:4'",
        "UPDATE approvals SET state = 'APPROVED' WHERE job_key = 'tg:12:4'",
        "UPDATE approvals SET state = 'DENIED' WHERE job_key = 'tg:11:4'",
        "UPDATE approvals SET state = 'PENDING', decided_by = NULL WHERE job_key = 'tg:11:4'",
    ],
    ids=["recorded without the owner being asked", "approved yet not recorded", "denied yet recorded", "never answered"],
)
def test_the_verdict_fails_when_the_owners_decisions_do_not_match_the_ledger(played, tmp_path, change):
    """A number that needed the owner is in the ledger only because the owner approved it:
    the demo checks that against the approvals the office stored, it does not just say so."""
    copy, target = _copy_of(played, tmp_path)
    assert demo.verdict(copy, played.sent)["ok"]
    with target:
        target.execute(change)
    target.close()
    verdict = demo.verdict(copy, played.sent)
    assert not verdict["ok"] and not verdict["owner"]["ok"]
    assert (verdict["lost"], verdict["wrong"], verdict["extra"]) == (0, 0, 0)


def test_the_demo_fails_when_a_turn_saved_before_the_kill_ran_again(played):
    found = demo.verdict(played.out / "office.db", played.sent)
    assert played.result["failures"] == [] and demo.failures(found, repeated=0) == []
    assert demo.failures(found, repeated=1) == ["1 model turn saved before the kill ran again after the restart"]
    assert demo.failures({**found, "ok": False, "lost": 1}, repeated=0) == ["the ledger does not match what was sent"]
