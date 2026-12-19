import sqlite3
from pathlib import Path

import pytest

from dryundo.catalog import get_case, shop_db
from dryundo.engine import (
    SqlRejected,
    apply_sql,
    checksum,
    connect,
    copy_database,
    dry_run,
    file_sha256,
    reject_unsafe_sql,
    test_rollback as prove_rollback,
)


def test_checksum_is_stable_and_independent_of_insert_order(tmp_path: Path):
    first = checksum(shop_db())
    second = checksum(shop_db())
    assert first["overall"] == second["overall"]
    assert first["tables"]["customers"] == second["tables"]["customers"]

    left = tmp_path / "left.db"
    right = tmp_path / "right.db"
    for path, order in ((left, (1, 2, 3)), (right, (3, 1, 2))):
        conn = sqlite3.connect(path)
        conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
        conn.executemany("INSERT INTO items VALUES (?, ?)", [(i, f"n{i}") for i in order])
        conn.commit()
        conn.close()
    assert checksum(left)["overall"] == checksum(right)["overall"]
    assert file_sha256(left) != file_sha256(right)


def test_copy_and_readonly_do_not_change_the_real_file(tmp_path: Path):
    real = tmp_path / "real.db"
    copy_database(shop_db(), real)
    before = file_sha256(real)
    logical = checksum(real)["overall"]
    again = checksum(real)["overall"]
    assert file_sha256(real) == before
    assert again == logical


def test_email_drop_loses_1204_rows(tmp_path: Path):
    case = get_case("f02-drop-email")
    result = dry_run(shop_db(), case["up_sql"], tmp_path / "work")
    assert result["ok"]
    dropped = result["diff"]["columns_dropped"]
    assert dropped == [{"table": "customers", "column": "email", "non_null_lost": 1204}]
    assert result["diff"]["rows_losing_data"] == 1204
    assert len(result["diff"]["samples"]) <= 20
    assert result["checksum_before"]["overall"] != result["checksum_after"]["overall"]


def test_split_name_matches_and_aggregate_mismatches(tmp_path: Path):
    split = get_case("f03-split-name")
    proof = prove_rollback(shop_db(), split["up_sql"], split["down_sql"], tmp_path / "split")
    assert proof["status"] == "MATCH"
    assert proof["match"] is True

    rolled = get_case("f05-daily-totals")
    broken = prove_rollback(shop_db(), rolled["up_sql"], rolled["down_sql"], tmp_path / "agg")
    assert broken["status"] == "MISMATCH"
    assert broken["match"] is False


def test_broken_down_sql_is_a_checksum_mismatch(tmp_path: Path):
    case = get_case("s16-broken-rollback")
    probed = dry_run(shop_db(), case["up_sql"], tmp_path / "up")
    assert probed["diff"]["rows_losing_data"] == 0
    proof = prove_rollback(shop_db(), case["up_sql"], case["down_sql"], tmp_path / "down")
    assert proof["status"] == "MISMATCH"


def test_unsafe_sql_is_rejected(tmp_path: Path):
    with pytest.raises(SqlRejected):
        reject_unsafe_sql("ATTACH DATABASE 'other.db' AS other; DROP TABLE customers;")
    with pytest.raises(SqlRejected):
        reject_unsafe_sql("VACUUM/*hide*/INTO '/tmp/escaped.db';")
    source = tmp_path / "src.db"
    conn = sqlite3.connect(source)
    conn.execute("CREATE TABLE t (x INTEGER)")
    conn.execute("INSERT INTO t VALUES (1)")
    conn.commit()
    conn.close()
    target = tmp_path / "copy.db"
    copy_database(source, target)
    escaped = tmp_path / "escaped.db"
    with pytest.raises(SqlRejected):
        apply_sql(target, "VACUUM INTO '" + str(escaped) + "';")
    assert not escaped.exists()
    held = connect(target)
    try:
        with pytest.raises(sqlite3.Error):
            held.executescript("VACUUM INTO '" + str(escaped) + "';")
    finally:
        held.close()
    assert not escaped.exists()
