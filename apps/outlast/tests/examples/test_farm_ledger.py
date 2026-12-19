"""The farm's facts, the ledger, the rules that ask for the owner, and the totals. All code."""

from __future__ import annotations

import sqlite3

import pytest

from examples.farmhand import ledger
from examples.farmhand.reading import Event, ReportDraft

DAY = "2026-12-18"


def draft(*events: dict) -> ReportDraft:
    return ReportDraft(events=[Event(**e) for e in events])


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    ledger.set_up(c)
    yield c
    c.close()


def record(conn, key: str, *events: dict, day: str = DAY, reading: str = "agree") -> None:
    rows = ledger.rows_for(key, draft(*events), day=day, reading=reading, reporter="staff-1", at=1.0)
    with conn:
        ledger.write(conn, rows)


def test_the_farm_is_set_up_once(conn):
    ledger.set_up(conn)  # a second start changes nothing
    facts = ledger.facts(conn)
    assert facts.pens == {1: 2000, 2: 2000, 3: 1800, 4: 1500}
    assert facts.customers == {"mama tunde", "alhaji musa", "iya bose", "chinedu"}
    assert (facts.price_low, facts.price_high) == (4500, 5500)


def test_an_ordinary_report_raises_nothing(conn):
    ordinary = draft(
        {"kind": "mortality", "pen": 1, "count": 2},
        {"kind": "feed", "bags": 4, "pen": 1},
        {"kind": "collection", "crates": 58, "pen": 1},
        {"kind": "sale", "crates": 20, "unit_price": 4800},
        {"kind": "sale", "crates": 15, "unit_price": 5000, "customer": "Mama Tunde", "paid": False},
    )
    assert ledger.anomalies(ordinary, conn, DAY) == []


def test_many_deaths_in_one_pen_ask_for_the_owner(conn):
    assert ledger.anomalies(draft({"kind": "mortality", "pen": 4, "count": 5}), conn, DAY) == []
    assert ledger.anomalies(draft({"kind": "mortality", "pen": 3, "count": 12}), conn, DAY) == [
        "12 birds died in pen 3; its average over the last 7 days is 0.0 a day"
    ]


def test_the_death_limit_is_twice_the_pens_seven_day_average(conn):
    for n in range(1, 8):  # six a day for the seven days before
        record(conn, f"old-{n}", {"kind": "mortality", "pen": 2, "count": 6}, day=f"2026-12-{18 - n:02d}")
    record(conn, "older", {"kind": "mortality", "pen": 2, "count": 500}, day="2026-12-10")  # outside the week
    record(conn, "other-pen", {"kind": "mortality", "pen": 1, "count": 90}, day="2026-12-17")
    assert ledger.anomalies(draft({"kind": "mortality", "pen": 2, "count": 12}), conn, DAY) == []
    assert ledger.anomalies(draft({"kind": "mortality", "pen": 2, "count": 13}), conn, DAY) == [
        "13 birds died in pen 2; its average over the last 7 days is 6.0 a day"
    ]


def test_a_pen_the_farm_does_not_have_and_more_deaths_than_a_pen_holds(conn):
    assert ledger.anomalies(draft({"kind": "collection", "crates": 40, "pen": 9}), conn, DAY) == [
        "pen 9 is not a pen on this farm"
    ]
    assert ledger.anomalies(draft({"kind": "mortality", "pen": 4, "count": 1600}), conn, DAY) == [
        "1600 birds reported dead in pen 4, which holds 1500"
    ]


def test_an_unusual_price_and_an_unknown_customer_ask_for_the_owner(conn):
    assert ledger.anomalies(draft({"kind": "sale", "crates": 12, "unit_price": 3000}), conn, DAY) == [
        "₦3,000 a crate is outside the usual ₦4,500 to ₦5,500"
    ]
    credit = draft({"kind": "sale", "crates": 40, "unit_price": 4800, "customer": "Mr Kola", "paid": False})
    assert ledger.anomalies(credit, conn, DAY) == ["'Mr Kola' is not a known customer"]


def test_a_payment_larger_than_the_debt_asks_for_the_owner(conn):
    record(conn, "s1", {"kind": "sale", "crates": 10, "unit_price": 5000, "customer": "Iya Bose", "paid": False})
    assert ledger.anomalies(draft({"kind": "payment", "customer": "iya bose", "amount": 50000}), conn, DAY) == []
    assert ledger.anomalies(draft({"kind": "payment", "customer": "Iya Bose", "amount": 60000}), conn, DAY) == [
        "Iya Bose paid ₦60,000 but owes ₦50,000"
    ]


def test_one_job_writes_its_rows_once(conn):
    record(conn, "tg:1:7", {"kind": "mortality", "pen": 2, "count": 3}, {"kind": "feed", "bags": 5})
    with pytest.raises(sqlite3.IntegrityError):
        record(conn, "tg:1:7", {"kind": "mortality", "pen": 2, "count": 3}, {"kind": "feed", "bags": 5})
    rows = conn.execute("SELECT job_key, seq, kind, pen, quantity FROM farm_ledger ORDER BY id").fetchall()
    assert rows == [("tg:1:7", 0, "mortality", 2, 3), ("tg:1:7", 1, "feed", None, 5)]


def test_a_new_customer_joins_the_list_when_their_record_is_written(conn):
    record(conn, "s9", {"kind": "sale", "crates": 40, "unit_price": 4800, "customer": "Mr Kola", "paid": False})
    assert "mr kola" in ledger.facts(conn).customers


def test_totals_and_debts_are_computed_from_the_rows(conn):
    record(conn, "a", {"kind": "mortality", "pen": 3, "count": 12}, {"kind": "feed", "bags": 4},
           {"kind": "sale", "crates": 20, "unit_price": 4800, "paid": True})
    record(conn, "b", {"kind": "collection", "crates": 58, "pen": 1}, {"kind": "mortality", "pen": 1, "count": 2})
    record(conn, "c", {"kind": "sale", "crates": 15, "unit_price": 5000, "customer": "Mama Tunde", "paid": False},
           reading="single_read")
    record(conn, "d", {"kind": "payment", "customer": "Mama Tunde", "amount": 50000})
    record(conn, "e", {"kind": "collection", "crates": 99, "pen": 2}, day="2026-12-17")  # another day
    assert ledger.today(conn, DAY) == {
        "day": DAY,
        "reports": 4,
        "single_read": 1,
        "birds_died": {1: 2, 3: 12},
        "bags_of_feed": 4,
        "crates_collected": 58,
        "crates_sold": 35,
        "sales": 171_000,
        "cash_in": 146_000,
        "credit_given": 75_000,
    }
    assert ledger.owing(conn) == {"Mama Tunde": 25_000}
    text = ledger.render_today(ledger.today(conn, DAY), ledger.owing(conn))
    assert "birds died: 14 (pen 1: 2, pen 3: 12)" in text and "owed to the farm: ₦25,000 (Mama Tunde ₦25,000)" in text


def test_the_office_command_refuses_to_start_without_a_token_or_a_key(tmp_path, monkeypatch, capsys):
    from examples.farmhand.__main__ import main

    monkeypatch.delenv("OUTLAST_A2A_TOKEN", raising=False)
    assert main(["office", "--dir", str(tmp_path)]) == 2
    assert "OUTLAST_A2A_TOKEN" in capsys.readouterr().err

    monkeypatch.setenv("OUTLAST_A2A_TOKEN", "t" * 32)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert main(["office", "--dir", str(tmp_path), "--provider", "groq"]) == 2
    assert "GROQ_API_KEY" in capsys.readouterr().err
    assert not (tmp_path / "office.db").exists()  # nothing was set up
