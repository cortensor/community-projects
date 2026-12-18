import datetime
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
from deadline_scout import parse_registry, ranked_table

SAMPLE = pathlib.Path(__file__).parent.parent / "samples" / "registry.md"


def test_parse_sorts_by_deadline_and_skips_undated():
    items = parse_registry(SAMPLE.read_text(encoding="utf-8"))
    assert len(items) == 5
    assert items[0]["deadline"] == "2026-12-19"
    assert items[-1]["deadline"] == "2027-01-12"
    assert all("ProofOfSolve" not in i["title"] for i in items)


def test_ranked_table_day_offsets():
    items = parse_registry(SAMPLE.read_text(encoding="utf-8"))
    table = ranked_table(items, datetime.date(2026, 12, 18))
    assert "2026-12-19 (+1d)" in table
    assert "$1,150" in table


def test_bad_date_skipped():
    assert parse_registry("- X: deadline 2026-13-40\n") == []


def test_star_bullet():
    assert parse_registry("* A: 2027-01-01 $5\n")[0]["title"] == "A"

def test_non_bullet_skipped():
    assert parse_registry("A 2027-01-01\n") == []

def test_prize_usdt():
    assert parse_registry("- A: 2027-01-01 1,500 USDT\n")[0]["prize"] == "1,500 USDT"

def test_prize_k():
    assert parse_registry("- A: 2027-01-01 $10k\n")[0]["prize"] == "$10k"

def test_no_prize_empty():
    assert parse_registry("- A: 2027-01-01\n")[0]["prize"] == ""

def test_title_strips_markdown():
    assert parse_registry("- **Bold** thing: 2027-01-01\n")[0]["title"] == "Bold thing"

def test_duplicate_dates_kept():
    assert len(parse_registry("- A: 2027-01-01\n- B: 2027-01-01\n")) == 2

def test_past_deadline_negative_offset():
    items = parse_registry("- A: 2026-01-01\n")
    assert "(-" in ranked_table(items, datetime.date(2026, 12, 18))

def test_today_offset_zero():
    items = parse_registry("- A: 2026-12-18\n")
    assert "(+0d)" in ranked_table(items, datetime.date(2026, 12, 18))

def test_leap_day():
    assert parse_registry("- A: 2028-02-29\n")[0]["deadline"] == "2028-02-29"

def test_invalid_leap_day_skipped():
    assert parse_registry("- A: 2027-02-29\n") == []

def test_empty_text():
    assert parse_registry("") == []

def test_title_truncated():
    items = parse_registry("- " + "x"*200 + ": 2027-01-01\n")
    assert len(items[0]["title"]) <= 80

def test_sort_stable_year_boundary():
    items = parse_registry("- B: 2027-01-01\n- A: 2026-12-31\n")
    assert [i["title"] for i in items] == ["A", "B"]

def test_archive_tool_records():
    import deadline_scout as ds
    ds._state["archived"] = []
    fn = getattr(ds.archive_item, "fn", ds.archive_item)
    try:
        out = fn("Skip me")
    except TypeError:
        out = ds.archive_item("Skip me")
    assert "Skip me" in str(out)

def test_ranked_table_no_prize_no_trailing_space():
    items = parse_registry("- A: 2027-01-01\n")
    assert ranked_table(items, datetime.date(2026,12,18)).endswith("A")

def test_first_date_wins():
    items = parse_registry("- A: 2027-01-01 moved 2027-02-01\n")
    assert items[0]["deadline"] == "2027-01-01"

def test_btc_prize():
    assert "BTC" in parse_registry("- A: 2027-01-01 2 BTC\n")[0]["prize"]
