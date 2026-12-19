"""Deterministic SQLite copy, checksum, diff, and rollback proof.

No model is involved. Checksums cover schema structure and every row value.
They do not cover SQLite file bytes, so a logical restore still matches after
ALTER TABLE rewrites column order.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

SQL_MAX_CHARS = 100_000
STATEMENT_TIMEOUT_SECONDS = 5.0
SAMPLE_CAP = 20

# Words that can write or read a file outside the database being migrated.
# VACUUM INTO is included: SQLite treats that statement as an attach of the
# destination path. Comment text is removed before this scan so a split
# keyword cannot hide the statement.
_FORBIDDEN_SQL = re.compile(
    r"\b(attach|detach|load_extension|readfile|writefile|edit|vacuum|dbpage)\b",
    re.IGNORECASE,
)
_DANGEROUS_FUNCTIONS = frozenset(
    {"writefile", "readfile", "edit", "load_extension", "fts3_tokenizer"}
)
_DANGEROUS_PRAGMAS = frozenset(
    {"temp_store_directory", "data_store_directory", "writable_schema"}
)


class SqlRejected(ValueError):
    """The statement is outside the sandbox DryUndo will execute."""


class SqlFailed(RuntimeError):
    """SQLite rejected the migration."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _quote_ident(name: str) -> str:
    if not isinstance(name, str) or name == "" or "\x00" in name:
        raise SqlRejected("Invalid SQLite identifier")
    return '"' + name.replace('"', '""') + '"'


def _canonical_value(value: Any) -> Any:
    if value is None or isinstance(value, (str, int)) and not isinstance(value, bool):
        return value
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, float):
        return {"$f": format(value, ".12g")}
    if isinstance(value, bytes):
        return {"$b": value.hex()}
    return {"$s": str(value)}


def _dumps(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def _strip_sql_comments(sql: str) -> str:
    """Replace comments with spaces. String literals are left in place."""

    out: list[str] = []
    i = 0
    n = len(sql)
    while i < n:
        if sql.startswith("/*", i):
            end = sql.find("*/", i + 2)
            out.append(" ")
            if end < 0:
                break
            i = end + 2
            continue
        if sql.startswith("--", i):
            end = sql.find("\n", i)
            out.append(" ")
            if end < 0:
                break
            i = end
            continue
        char = sql[i]
        if char in {"'", '"', "`"}:
            out.append(char)
            i += 1
            while i < n:
                out.append(sql[i])
                if sql[i] == char:
                    i += 1
                    if i < n and sql[i] == char:
                        out.append(sql[i])
                        i += 1
                        continue
                    break
                i += 1
            continue
        out.append(char)
        i += 1
    return "".join(out)


def reject_unsafe_sql(sql: str) -> str:
    if not isinstance(sql, str):
        raise SqlRejected("SQL must be text")
    text = sql.strip()
    if not text:
        raise SqlRejected("SQL is empty")
    if len(text) > SQL_MAX_CHARS:
        raise SqlRejected(f"SQL exceeds {SQL_MAX_CHARS} characters")
    if "\x00" in text:
        raise SqlRejected("SQL contains a NUL byte")
    scanned = _strip_sql_comments(text)
    if _FORBIDDEN_SQL.search(scanned):
        raise SqlRejected(
            "SQL contains a statement DryUndo will not run "
            "(ATTACH, DETACH, VACUUM INTO, load_extension, or file I/O)"
        )
    return text


def connect(path: Path, *, readonly: bool = False) -> sqlite3.Connection:
    target = Path(path).resolve()
    if readonly:
        uri = f"file:{quote(str(target), safe='/')}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
    else:
        conn = sqlite3.connect(target)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    _install_guard(conn)
    return conn


def _harden_connection(conn: sqlite3.Connection) -> None:
    """Turn off extension loading and schema features that can rewrite files."""

    setconfig = getattr(conn, "setconfig", None)
    if setconfig is None:
        return
    for name, enabled in (
        ("SQLITE_DBCONFIG_ENABLE_LOAD_EXTENSION", False),
        ("SQLITE_DBCONFIG_DEFENSIVE", True),
        ("SQLITE_DBCONFIG_TRUSTED_SCHEMA", False),
        ("SQLITE_DBCONFIG_WRITABLE_SCHEMA", False),
    ):
        flag = getattr(sqlite3, name, None)
        if flag is None:
            continue
        try:
            setconfig(flag, enabled)
        except sqlite3.Error:
            continue


def _install_guard(conn: sqlite3.Connection) -> None:
    started = time.monotonic()

    def progress() -> int:
        if time.monotonic() - started > STATEMENT_TIMEOUT_SECONDS:
            return 1
        return 0

    conn.set_progress_handler(progress, 10_000)
    _harden_connection(conn)
    attach = getattr(sqlite3, "SQLITE_ATTACH", None)
    detach = getattr(sqlite3, "SQLITE_DETACH", None)
    function = getattr(sqlite3, "SQLITE_FUNCTION", None)
    pragma = getattr(sqlite3, "SQLITE_PRAGMA", None)
    if attach is None:
        return

    def authorizer(action, arg1, arg2, db_name, source):  # noqa: ARG001
        # VACUUM INTO arrives as SQLITE_ATTACH with the destination path.
        if action in {attach, detach}:
            return sqlite3.SQLITE_DENY
        if function is not None and action == function:
            name = str(arg2 or arg1 or "").lower()
            if name in _DANGEROUS_FUNCTIONS:
                return sqlite3.SQLITE_DENY
        if pragma is not None and action == pragma:
            name = str(arg1 or "").split(".", 1)[-1].lower()
            if name in _DANGEROUS_PRAGMAS:
                return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    conn.set_authorizer(authorizer)


def copy_database(source: Path, dest: Path) -> None:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        dest.unlink()
    src = connect(source, readonly=True)
    dst = sqlite3.connect(dest)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    rw = sqlite3.connect(dest)
    try:
        rw.execute("PRAGMA journal_mode=DELETE")
        rw.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        rw.commit()
    finally:
        rw.close()
    for sidecar in (Path(str(dest) + "-wal"), Path(str(dest) + "-shm")):
        if sidecar.exists():
            sidecar.unlink()


def _user_tables(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        """
        SELECT name FROM sqlite_master
        WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
        ORDER BY name
        """
    ).fetchall()
    return [row["name"] for row in rows]


def _columns(conn: sqlite3.Connection, table: str) -> list[dict[str, Any]]:
    rows = conn.execute(f"PRAGMA table_info({_quote_ident(table)})").fetchall()
    columns = []
    for row in rows:
        columns.append(
            {
                "name": row["name"],
                "type": (row["type"] or "").upper(),
                "notnull": int(row["notnull"]),
                "default": None if row["dflt_value"] is None else str(row["dflt_value"]),
                "pk": int(row["pk"]),
            }
        )
    return columns


def _indexes(conn: sqlite3.Connection, table: str) -> list[dict[str, Any]]:
    found = []
    for row in conn.execute(f"PRAGMA index_list({_quote_ident(table)})"):
        name = row["name"]
        if str(name).startswith("sqlite_autoindex"):
            continue
        info = conn.execute(f"PRAGMA index_info({_quote_ident(name)})").fetchall()
        found.append(
            {
                "name": name,
                "unique": int(row["unique"]),
                "columns": [item["name"] for item in info],
            }
        )
    found.sort(key=lambda item: item["name"])
    return found


def _foreign_keys(conn: sqlite3.Connection, table: str) -> list[dict[str, Any]]:
    found = []
    for row in conn.execute(f"PRAGMA foreign_key_list({_quote_ident(table)})"):
        found.append(
            {
                "from": row["from"],
                "to": row["to"],
                "table": row["table"],
                "on_update": row["on_update"],
                "on_delete": row["on_delete"],
            }
        )
    found.sort(key=lambda item: (item["table"], item["from"], item["to"] or ""))
    return found


def _primary_key(columns: list[dict[str, Any]]) -> list[str]:
    keyed = [column for column in columns if column["pk"] > 0]
    keyed.sort(key=lambda column: column["pk"])
    return [column["name"] for column in keyed]


def snapshot(conn: sqlite3.Connection) -> dict[str, Any]:
    tables: dict[str, Any] = {}
    for name in _user_tables(conn):
        columns = _columns(conn, name)
        pk_cols = _primary_key(columns)
        quoted_cols = ", ".join(_quote_ident(column["name"]) for column in columns)
        order_cols = pk_cols or []
        if order_cols:
            order_sql = ", ".join(_quote_ident(column) for column in order_cols)
            query = (
                f"SELECT rowid AS _rowid, {quoted_cols} FROM {_quote_ident(name)} "
                f"ORDER BY {order_sql}"
            )
        else:
            query = (
                f"SELECT rowid AS _rowid, {quoted_cols} FROM {_quote_ident(name)} "
                "ORDER BY rowid"
            )
        rows = []
        for record in conn.execute(query):
            values = {column["name"]: record[column["name"]] for column in columns}
            if pk_cols:
                pk = tuple(record[column] for column in pk_cols)
            else:
                pk = (record["_rowid"],)
            rows.append({"pk": pk, "rowid": record["_rowid"], "values": values})
        tables[name] = {
            "columns": columns,
            "indexes": _indexes(conn, name),
            "foreign_keys": _foreign_keys(conn, name),
            "rows": rows,
        }
    return tables


def _table_payload(table: dict[str, Any]) -> dict[str, Any]:
    columns = sorted(table["columns"], key=lambda column: column["name"])
    rows = []
    for row in sorted(table["rows"], key=lambda item: _pk_sort_key(item["pk"])):
        rows.append(
            {
                "pk": [_canonical_value(part) for part in row["pk"]],
                "values": {
                    key: _canonical_value(value)
                    for key, value in sorted(row["values"].items())
                },
            }
        )
    return {
        "columns": columns,
        "foreign_keys": table["foreign_keys"],
        "indexes": table["indexes"],
        "rows": rows,
    }


def _pk_sort_key(pk: tuple[Any, ...]) -> tuple[Any, ...]:
    key = []
    for part in pk:
        if part is None:
            key.append((0, ""))
        elif isinstance(part, (int, float)) and not isinstance(part, bool):
            key.append((1, float(part)))
        else:
            key.append((2, str(part)))
    return tuple(key)


def checksum(path: Path) -> dict[str, Any]:
    conn = connect(path, readonly=True)
    try:
        tables = snapshot(conn)
    finally:
        conn.close()
    per_table: dict[str, str] = {}
    for name in sorted(tables):
        encoded = _dumps(_table_payload(tables[name])).encode("utf-8")
        per_table[name] = hashlib.sha256(encoded).hexdigest()
    overall_src = "\n".join(f"{name} {digest}" for name, digest in per_table.items())
    overall = hashlib.sha256(overall_src.encode("utf-8")).hexdigest()
    return {"overall": overall, "tables": per_table}


def _is_lossy(before: Any, after: Any) -> bool:
    if before == after:
        return False
    if before is None:
        return False
    if after is None:
        return True

    def as_number(value: Any) -> float | None:
        if isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, str):
            try:
                return float(value)
            except ValueError:
                return None
        return None

    left = as_number(before)
    right = as_number(after)
    if left is not None and right is not None and abs(left - right) > 1e-9:
        return True
    return False


def _same_column_sequence(
    before_rows: dict[tuple, dict[str, Any]],
    after_rows: dict[tuple, dict[str, Any]],
    dropped: str,
    added: str,
) -> bool:
    if set(before_rows) != set(after_rows):
        return False
    for pk in before_rows:
        if before_rows[pk].get(dropped) != after_rows[pk].get(added):
            return False
    return True


def _row_map(table: dict[str, Any]) -> dict[tuple, dict[str, Any]]:
    return {row["pk"]: row["values"] for row in table["rows"]}


def diff_snapshots(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    before_names = set(before)
    after_names = set(after)
    tables_dropped = sorted(before_names - after_names)
    tables_added = sorted(after_names - before_names)

    columns_dropped: list[dict[str, Any]] = []
    columns_added: list[dict[str, Any]] = []
    columns_renamed: list[dict[str, Any]] = []
    type_changes: list[dict[str, Any]] = []
    indexes_added: list[str] = []
    indexes_dropped: list[str] = []
    samples: list[dict[str, Any]] = []
    losing: set[tuple[str, tuple]] = set()
    changed: set[tuple[str, tuple]] = set()
    deleted = 0
    inserted = 0

    def add_sample(sample: dict[str, Any]) -> None:
        if len(samples) < SAMPLE_CAP:
            samples.append(sample)

    for name in tables_dropped:
        rows = before[name]["rows"]
        deleted += len(rows)
        for row in rows:
            losing.add((name, row["pk"]))
            add_sample(
                {
                    "kind": "row_deleted",
                    "table": name,
                    "pk": list(row["pk"]),
                    "before": {
                        key: _jsonable(value) for key, value in row["values"].items()
                    },
                }
            )

    for name in tables_added:
        inserted += len(after[name]["rows"])

    for name in sorted(before_names & after_names):
        left = before[name]
        right = after[name]
        left_cols = {column["name"]: column for column in left["columns"]}
        right_cols = {column["name"]: column for column in right["columns"]}
        left_rows = _row_map(left)
        right_rows = _row_map(right)
        dropped_names = sorted(set(left_cols) - set(right_cols))
        added_names = sorted(set(right_cols) - set(left_cols))
        renamed: set[str] = set()
        used_added: set[str] = set()
        for dropped_name in dropped_names:
            for added_name in added_names:
                if added_name in used_added:
                    continue
                if _same_column_sequence(left_rows, right_rows, dropped_name, added_name):
                    renamed.add(dropped_name)
                    used_added.add(added_name)
                    columns_renamed.append(
                        {"table": name, "from": dropped_name, "to": added_name}
                    )
                    break
        for dropped_name in dropped_names:
            if dropped_name in renamed:
                continue
            non_null = sum(
                1 for values in left_rows.values() if values.get(dropped_name) is not None
            )
            columns_dropped.append(
                {"table": name, "column": dropped_name, "non_null_lost": non_null}
            )
            for pk, values in left_rows.items():
                if values.get(dropped_name) is not None:
                    losing.add((name, pk))
                    add_sample(
                        {
                            "kind": "column_dropped",
                            "table": name,
                            "column": dropped_name,
                            "pk": list(pk),
                            "before": _jsonable(values.get(dropped_name)),
                        }
                    )
        for added_name in added_names:
            if added_name in used_added:
                continue
            columns_added.append({"table": name, "column": added_name})
        for column_name in sorted(set(left_cols) & set(right_cols)):
            if left_cols[column_name]["type"] != right_cols[column_name]["type"]:
                type_changes.append(
                    {
                        "table": name,
                        "column": column_name,
                        "before": left_cols[column_name]["type"],
                        "after": right_cols[column_name]["type"],
                    }
                )
        left_idx = {item["name"] for item in left["indexes"]}
        right_idx = {item["name"] for item in right["indexes"]}
        indexes_added.extend(f"{name}.{item}" for item in sorted(right_idx - left_idx))
        indexes_dropped.extend(f"{name}.{item}" for item in sorted(left_idx - right_idx))

        for pk in sorted(set(left_rows) - set(right_rows), key=_pk_sort_key):
            deleted += 1
            losing.add((name, pk))
            add_sample(
                {
                    "kind": "row_deleted",
                    "table": name,
                    "pk": list(pk),
                    "before": {key: _jsonable(value) for key, value in left_rows[pk].items()},
                }
            )
        inserted += len(set(right_rows) - set(left_rows))
        shared_cols = sorted(set(left_cols) & set(right_cols))
        for pk in sorted(set(left_rows) & set(right_rows), key=_pk_sort_key):
            row_changed = False
            for column_name in shared_cols:
                old = left_rows[pk].get(column_name)
                new = right_rows[pk].get(column_name)
                if old == new:
                    continue
                row_changed = True
                if _is_lossy(old, new):
                    losing.add((name, pk))
                    add_sample(
                        {
                            "kind": "value_lost",
                            "table": name,
                            "column": column_name,
                            "pk": list(pk),
                            "before": _jsonable(old),
                            "after": _jsonable(new),
                        }
                    )
                else:
                    add_sample(
                        {
                            "kind": "value_changed",
                            "table": name,
                            "column": column_name,
                            "pk": list(pk),
                            "before": _jsonable(old),
                            "after": _jsonable(new),
                        }
                    )
            if row_changed:
                changed.add((name, pk))

    aggregation = False
    for dropped_name in tables_dropped:
        dropped_count = len(before[dropped_name]["rows"])
        if dropped_count == 0:
            continue
        for added_name in tables_added:
            if len(after[added_name]["rows"]) < dropped_count:
                aggregation = True

    return {
        "tables_added": tables_added,
        "tables_dropped": tables_dropped,
        "columns_added": columns_added,
        "columns_dropped": columns_dropped,
        "columns_renamed": columns_renamed,
        "type_changes": type_changes,
        "indexes_added": indexes_added,
        "indexes_dropped": indexes_dropped,
        "rows_deleted": deleted,
        "rows_inserted": inserted,
        "rows_changed": len(changed),
        "rows_losing_data": len(losing),
        "aggregation": aggregation,
        "samples": samples,
    }


def _jsonable(value: Any) -> Any:
    if isinstance(value, bytes):
        return {"$b": value.hex()}
    if isinstance(value, float):
        return json.loads(json.dumps(value))
    return value


def foreign_key_violations(path: Path) -> dict[str, Any]:
    conn = connect(path, readonly=True)
    try:
        try:
            rows = conn.execute("PRAGMA foreign_key_check").fetchall()
        except sqlite3.Error as exc:
            return {"count": 1, "error": str(exc), "samples": []}
        samples = []
        for row in rows[:SAMPLE_CAP]:
            samples.append(
                {
                    "table": row[0],
                    "rowid": row[1],
                    "parent": row[2],
                    "fkid": row[3],
                }
            )
        return {"count": len(rows), "error": None, "samples": samples}
    finally:
        conn.close()


def apply_sql(path: Path, sql: str) -> None:
    text = reject_unsafe_sql(sql)
    conn = connect(path, readonly=False)
    try:
        try:
            conn.executescript(text)
            conn.commit()
        except sqlite3.Error as exc:
            try:
                conn.rollback()
            except sqlite3.Error:
                pass
            raise SqlFailed(str(exc)) from exc
    finally:
        conn.close()


def dry_run(source: Path, up_sql: str, work_dir: Path) -> dict[str, Any]:
    """Copy ``source``, apply ``up_sql``, and diff the copy against the original."""

    work_dir.mkdir(parents=True, exist_ok=True)
    before = checksum(source)
    copy_path = work_dir / "dry-run.db"
    copy_database(source, copy_path)
    try:
        apply_sql(copy_path, up_sql)
    except (SqlFailed, SqlRejected) as exc:
        return {
            "ok": False,
            "error": str(exc),
            "checksum_before": before,
            "checksum_after": None,
            "diff": None,
            "foreign_keys": None,
            "copy_path": str(copy_path),
        }
    after = checksum(copy_path)
    before_conn = connect(source, readonly=True)
    after_conn = connect(copy_path, readonly=True)
    try:
        diff = diff_snapshots(snapshot(before_conn), snapshot(after_conn))
    finally:
        before_conn.close()
        after_conn.close()
    fks = foreign_key_violations(copy_path)
    diff["fk_violations"] = fks["count"]
    diff["fk_samples"] = fks["samples"]
    diff["fk_error"] = fks["error"]
    return {
        "ok": True,
        "error": None,
        "checksum_before": before,
        "checksum_after": after,
        "diff": diff,
        "foreign_keys": fks,
        "copy_path": str(copy_path),
    }


def test_rollback(source: Path, up_sql: str, down_sql: str, work_dir: Path) -> dict[str, Any]:
    """Apply up then down on a fresh copy and compare the logical checksum."""

    original = checksum(source)
    if down_sql is None or not str(down_sql).strip():
        return {
            "status": "NO_DOWN",
            "match": False,
            "error": "No down-migration was provided",
            "checksum_original": original,
            "checksum_restored": None,
        }
    work_dir.mkdir(parents=True, exist_ok=True)
    copy_path = work_dir / "rollback.db"
    copy_database(source, copy_path)
    try:
        apply_sql(copy_path, up_sql)
    except (SqlFailed, SqlRejected) as exc:
        return {
            "status": "UP_FAILED",
            "match": False,
            "error": str(exc),
            "checksum_original": original,
            "checksum_restored": None,
        }
    try:
        apply_sql(copy_path, down_sql)
    except (SqlFailed, SqlRejected) as exc:
        return {
            "status": "DOWN_FAILED",
            "match": False,
            "error": str(exc),
            "checksum_original": original,
            "checksum_restored": None,
        }
    restored = checksum(copy_path)
    match = restored["overall"] == original["overall"]
    return {
        "status": "MATCH" if match else "MISMATCH",
        "match": match,
        "error": None,
        "checksum_original": original,
        "checksum_restored": restored,
    }


def classify(diff: dict[str, Any] | None, rollback: dict[str, Any], up_error: str | None) -> str:
    if up_error:
        return "failed"
    status = rollback.get("status")
    if status in {"DOWN_FAILED", "UP_FAILED"}:
        return "failed"
    if not diff:
        return "failed"
    losing = int(diff.get("rows_losing_data") or 0)
    fk = int(diff.get("fk_violations") or 0)
    match = bool(rollback.get("match"))
    if diff.get("aggregation") and not match:
        return "irreversible"
    if losing or fk:
        return "destructive"
    if not match:
        return "irreversible"
    return "safe"


def irreversible_steps(diff: dict[str, Any] | None, rollback: dict[str, Any]) -> list[str]:
    steps: list[str] = []
    if diff and diff.get("aggregation"):
        dropped = ", ".join(diff.get("tables_dropped") or []) or "a source table"
        added = ", ".join(diff.get("tables_added") or []) or "a summary table"
        steps.append(
            f"{dropped} was replaced by {added} with fewer rows, so the original rows cannot be rebuilt"
        )
    status = rollback.get("status")
    if status == "MISMATCH" and diff and not diff.get("rows_losing_data") and not diff.get("fk_violations"):
        steps.append("The down-migration runs, but the restored checksum does not match the original")
    if status == "DOWN_FAILED":
        steps.append("The down-migration raised an error on a fresh copy")
    if status == "NO_DOWN":
        steps.append("No down-migration was available to prove")
    return steps
