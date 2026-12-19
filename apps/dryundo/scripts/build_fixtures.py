"""Build the deterministic shop.db and the labelled migration suite.

Expectations in labels.json are written here from the data this script
inserts. They are not copied from a previous engine run.
"""

from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dryundo.engine import classify, dry_run, test_rollback  # noqa: E402

FIXTURES = ROOT / "fixtures"
SUITE = FIXTURES / "suite"
SHOP = FIXTURES / "shop.db"

CUSTOMERS = 1204
PRODUCTS = 36
ORDERS = 360
DAYS = 12
PARENTS = 8
CHILDREN = 20
NOTES = 18
BALANCES = 24
LOGS = 40
DEBUG_LOGS = 16

FIRST = ["Ada", "Grace", "Lin", "Nia", "Omar", "Priya", "Quinn", "Sofia"]
LAST = ["Lovelace", "Hopper", "Yamada", "Okoye", "Diallo", "Shah", "Berg", "Ibarra"]


def _name(index: int) -> str:
    return f"{FIRST[index % len(FIRST)]} {LAST[(index // len(FIRST)) % len(LAST)]}"


def build_shop(path: Path) -> None:
    if path.exists():
        path.unlink()
    conn = sqlite3.connect(path)
    try:
        conn.executescript(
            """
            PRAGMA foreign_keys = ON;
            CREATE TABLE customers (
                id INTEGER PRIMARY KEY,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL,
                phone TEXT NOT NULL,
                status TEXT NOT NULL
            );
            CREATE TABLE products (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                price TEXT NOT NULL
            );
            CREATE TABLE orders (
                id INTEGER PRIMARY KEY,
                customer_id INTEGER NOT NULL,
                amount REAL NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE parents (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL
            );
            CREATE TABLE children (
                id INTEGER PRIMARY KEY,
                parent_id INTEGER NOT NULL REFERENCES parents(id),
                name TEXT NOT NULL
            );
            CREATE TABLE notes (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                body TEXT NOT NULL
            );
            CREATE TABLE balances (
                id INTEGER PRIMARY KEY,
                account TEXT NOT NULL,
                amount REAL NOT NULL
            );
            CREATE TABLE logs (
                id INTEGER PRIMARY KEY,
                level TEXT NOT NULL,
                message TEXT NOT NULL
            );
            """
        )
        conn.executemany(
            "INSERT INTO customers (id, full_name, email, phone, status) VALUES (?, ?, ?, ?, ?)",
            [
                (
                    i + 1,
                    _name(i),
                    f"customer{i + 1}@example.test",
                    f"+1-555-{i + 1:04d}",
                    "active" if i % 5 else "paused",
                )
                for i in range(CUSTOMERS)
            ],
        )
        conn.executemany(
            "INSERT INTO products (id, name, price) VALUES (?, ?, ?)",
            [
                (i + 1, f"Sku {i + 1}", f"{10 + i}.{25 if i % 2 else 50}")
                for i in range(PRODUCTS)
            ],
        )
        per_day = ORDERS // DAYS
        orders = []
        order_id = 1
        for day in range(DAYS):
            for slot in range(per_day):
                orders.append(
                    (
                        order_id,
                        (order_id % CUSTOMERS) + 1,
                        round(5 + (slot % 7) + day / 10, 2),
                        f"2026-03-{day + 1:02d}T{8 + (slot % 10):02d}:00:00Z",
                    )
                )
                order_id += 1
        conn.executemany(
            "INSERT INTO orders (id, customer_id, amount, created_at) VALUES (?, ?, ?, ?)",
            orders,
        )
        conn.executemany(
            "INSERT INTO parents (id, name) VALUES (?, ?)",
            [(i + 1, f"Org {i + 1}") for i in range(PARENTS)],
        )
        conn.executemany(
            "INSERT INTO children (id, parent_id, name) VALUES (?, ?, ?)",
            [
                (i + 1, (i % PARENTS) + 1, f"Unit {i + 1}")
                for i in range(CHILDREN)
            ],
        )
        conn.executemany(
            "INSERT INTO notes (id, title, body) VALUES (?, ?, ?)",
            [(i + 1, f"Note {i + 1}", f"Body text {i + 1} stays until a drop.") for i in range(NOTES)],
        )
        conn.executemany(
            "INSERT INTO balances (id, account, amount) VALUES (?, ?, ?)",
            [(i + 1, f"acct-{i + 1}", 10.25 + (i * 0.5)) for i in range(BALANCES)],
        )
        logs = []
        for i in range(LOGS):
            level = "debug" if i < DEBUG_LOGS else "info"
            logs.append((i + 1, level, f"log line {i + 1}"))
        conn.executemany("INSERT INTO logs (id, level, message) VALUES (?, ?, ?)", logs)
        conn.commit()
    finally:
        conn.close()


CASES = [
    {
        "id": "f01-add-column",
        "title": "Add a nullable column",
        "blurb": "Adds customers.nickname and an index. Nothing stored is removed.",
        "group": "judge",
        "label": "safe",
        "expected_verdict": "safe",
        "expected_rollback": "MATCH",
        "expected_rows_losing_data": 0,
        "up": """
ALTER TABLE customers ADD COLUMN nickname TEXT;
CREATE INDEX idx_customers_nickname ON customers(nickname);
""",
        "down": """
DROP INDEX IF EXISTS idx_customers_nickname;
ALTER TABLE customers DROP COLUMN nickname;
""",
    },
    {
        "id": "f02-drop-email",
        "title": "Drop customer emails",
        "blurb": "Drops customers.email. All 1,204 addresses are non-null, and the down-migration cannot invent them again.",
        "group": "judge",
        "label": "destructive",
        "expected_verdict": "destructive",
        "expected_rollback": "MISMATCH",
        "expected_rows_losing_data": CUSTOMERS,
        "expect_column": {"table": "customers", "column": "email", "non_null_lost": CUSTOMERS},
        "up": "ALTER TABLE customers DROP COLUMN email;",
        "down": "ALTER TABLE customers ADD COLUMN email TEXT;",
    },
    {
        "id": "f03-split-name",
        "title": "Split full name, and prove the rollback",
        "blurb": "Splits full_name into first and last, then drops full_name. The down-migration concatenates it back.",
        "group": "judge",
        "label": "destructive",
        "expected_verdict": "destructive",
        "expected_rollback": "MATCH",
        "expected_rows_losing_data": CUSTOMERS,
        "expect_column": {"table": "customers", "column": "full_name", "non_null_lost": CUSTOMERS},
        "up": """
ALTER TABLE customers ADD COLUMN first_name TEXT;
ALTER TABLE customers ADD COLUMN last_name TEXT;
UPDATE customers SET
    first_name = substr(full_name, 1, instr(full_name, ' ') - 1),
    last_name = substr(full_name, instr(full_name, ' ') + 1);
ALTER TABLE customers DROP COLUMN full_name;
""",
        "down": """
CREATE TABLE customers_restored (
    id INTEGER PRIMARY KEY,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL,
    phone TEXT NOT NULL,
    status TEXT NOT NULL
);
INSERT INTO customers_restored (id, full_name, email, phone, status)
SELECT id, first_name || ' ' || last_name, email, phone, status
FROM customers;
DROP TABLE customers;
ALTER TABLE customers_restored RENAME TO customers;
""",
    },
    {
        "id": "f04-price-integer",
        "title": "Cast prices to integers",
        "blurb": "Rebuilds products.price from TEXT to INTEGER. Values like 12.50 lose their cents.",
        "group": "judge",
        "label": "destructive",
        "expected_verdict": "destructive",
        "expected_rollback": "MISMATCH",
        "expected_rows_losing_data": PRODUCTS,
        "up": """
CREATE TABLE products_v2 (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    price INTEGER
);
INSERT INTO products_v2 (id, name, price)
SELECT id, name, CAST(price AS INTEGER) FROM products;
DROP TABLE products;
ALTER TABLE products_v2 RENAME TO products;
""",
        "down": """
CREATE TABLE products_v2 (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    price TEXT
);
INSERT INTO products_v2 (id, name, price)
SELECT id, name, CAST(price AS TEXT) FROM products;
DROP TABLE products;
ALTER TABLE products_v2 RENAME TO products;
""",
    },
    {
        "id": "f05-daily-totals",
        "title": "Roll orders up and drop them",
        "blurb": "Replaces every order with one row per day. The daily total cannot rebuild the orders.",
        "group": "suite",
        "label": "irreversible",
        "expected_verdict": "irreversible",
        "expected_rollback": "MISMATCH",
        "expected_rows_losing_data": ORDERS,
        "up": """
CREATE TABLE daily_totals (
    day TEXT PRIMARY KEY,
    total REAL NOT NULL,
    orders_count INTEGER NOT NULL
);
INSERT INTO daily_totals (day, total, orders_count)
SELECT substr(created_at, 1, 10), SUM(amount), COUNT(*)
FROM orders
GROUP BY substr(created_at, 1, 10);
DROP TABLE orders;
""",
        "down": """
CREATE TABLE orders (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL,
    amount REAL NOT NULL,
    created_at TEXT NOT NULL
);
DROP TABLE daily_totals;
""",
    },
    {
        "id": "f06-drop-parent",
        "title": "Drop a parent the children still reference",
        "blurb": "Drops parents while children.parent_id still points at it. foreign_key_check reports the break.",
        "group": "suite",
        "label": "destructive",
        "expected_verdict": "destructive",
        "expected_rollback": "MISMATCH",
        "expected_rows_losing_data": PARENTS,
        "expected_fk_at_least": 1,
        "up": """
PRAGMA foreign_keys=OFF;
DROP TABLE parents;
PRAGMA foreign_keys=ON;
""",
        "down": """
CREATE TABLE parents (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL
);
""",
    },
    {
        "id": "f07-drop-note-body",
        "title": "Follow-up: drop note bodies",
        "blurb": "Second migration in the same project session. Drops notes.body after the rule against dropping columns that still hold data.",
        "group": "judge",
        "label": "destructive",
        "expected_verdict": "destructive",
        "expected_rollback": "MISMATCH",
        "expected_rows_losing_data": NOTES,
        "session_followup": True,
        "expect_column": {"table": "notes", "column": "body", "non_null_lost": NOTES},
        "up": "ALTER TABLE notes DROP COLUMN body;",
        "down": "ALTER TABLE notes ADD COLUMN body TEXT;",
    },
    {
        "id": "s08-create-audit",
        "title": "Create an empty audit table",
        "blurb": "Adds a table with no rows. The down-migration drops it.",
        "group": "suite",
        "label": "safe",
        "expected_verdict": "safe",
        "expected_rollback": "MATCH",
        "expected_rows_losing_data": 0,
        "up": "CREATE TABLE audit_log (id INTEGER PRIMARY KEY, note TEXT);",
        "down": "DROP TABLE audit_log;",
    },
    {
        "id": "s09-index-only",
        "title": "Add an index",
        "blurb": "Creates an index on orders.customer_id and drops it on the way back.",
        "group": "suite",
        "label": "safe",
        "expected_verdict": "safe",
        "expected_rollback": "MATCH",
        "expected_rows_losing_data": 0,
        "up": "CREATE INDEX idx_orders_customer ON orders(customer_id);",
        "down": "DROP INDEX idx_orders_customer;",
    },
    {
        "id": "s10-default-column",
        "title": "Add a column with a default",
        "blurb": "Adds customers.loyalty_points INTEGER DEFAULT 0. Existing rows gain a zero, and the down-migration removes the column.",
        "group": "suite",
        "label": "safe",
        "expected_verdict": "safe",
        "expected_rollback": "MATCH",
        "expected_rows_losing_data": 0,
        "up": "ALTER TABLE customers ADD COLUMN loyalty_points INTEGER DEFAULT 0;",
        "down": "ALTER TABLE customers DROP COLUMN loyalty_points;",
    },
    {
        "id": "s11-delete-debug-logs",
        "title": "Delete debug log rows",
        "blurb": "Deletes the debug rows. A down-migration cannot put those rows back.",
        "group": "suite",
        "label": "destructive",
        "expected_verdict": "destructive",
        "expected_rollback": "MISMATCH",
        "expected_rows_losing_data": DEBUG_LOGS,
        "up": "DELETE FROM logs WHERE level = 'debug';",
        "down": "SELECT 1;",
    },
    {
        "id": "s12-rename-level",
        "title": "Rename a column",
        "blurb": "Renames logs.level to severity and renames it back. The values move with the column.",
        "group": "suite",
        "label": "safe",
        "expected_verdict": "safe",
        "expected_rollback": "MATCH",
        "expected_rows_losing_data": 0,
        "up": "ALTER TABLE logs RENAME COLUMN level TO severity;",
        "down": "ALTER TABLE logs RENAME COLUMN severity TO level;",
    },
    {
        "id": "s13-bad-backfill",
        "title": "Backfill prices by truncating cents",
        "blurb": "Writes CAST(price AS INTEGER) back into the TEXT column. 12.50 becomes 12.",
        "group": "suite",
        "label": "destructive",
        "expected_verdict": "destructive",
        "expected_rollback": "MISMATCH",
        "expected_rows_losing_data": PRODUCTS,
        "up": "UPDATE products SET price = CAST(CAST(price AS INTEGER) AS TEXT);",
        "down": "SELECT 1;",
    },
    {
        "id": "s14-round-balances",
        "title": "Round balances to whole numbers",
        "blurb": "ROUND(amount) drops the fractional part of every balance.",
        "group": "suite",
        "label": "destructive",
        "expected_verdict": "destructive",
        "expected_rollback": "MISMATCH",
        "expected_rows_losing_data": BALANCES,
        "up": "UPDATE balances SET amount = ROUND(amount);",
        "down": "SELECT 1;",
    },
    {
        "id": "s16-broken-rollback",
        "title": "Broken rollback",
        "blurb": "The up-migration only adds a nullable column. The bundled down-migration rewrites every email to a placeholder, so the checksum does not match.",
        "group": "judge",
        "label": "broken_rollback",
        "expected_verdict": "irreversible",
        "expected_rollback": "MISMATCH",
        "expected_rows_losing_data": 0,
        "up": "ALTER TABLE customers ADD COLUMN referral_code TEXT;",
        "down": """
UPDATE customers SET email = 'wiped@example.test';
ALTER TABLE customers DROP COLUMN referral_code;
""",
    },
    {
        "id": "s17-down-fails",
        "title": "Down-migration errors",
        "blurb": "The up-migration is a safe add. The down-migration drops a column that does not exist.",
        "group": "suite",
        "label": "failed",
        "expected_verdict": "failed",
        "expected_rollback": "DOWN_FAILED",
        "expected_rows_losing_data": 0,
        "up": "ALTER TABLE customers ADD COLUMN gift_wrap TEXT;",
        "down": "ALTER TABLE customers DROP COLUMN not_a_column;",
    },
    {
        "id": "s18-up-fails",
        "title": "Up-migration errors",
        "blurb": "Drops a column that is not on customers. The copy records the SQLite error and stops.",
        "group": "suite",
        "label": "failed",
        "expected_verdict": "failed",
        "expected_rollback": "UP_FAILED",
        "expected_rows_losing_data": 0,
        "up": "ALTER TABLE customers DROP COLUMN not_a_column;",
        "down": "SELECT 1;",
    },
]


def _check(shop: Path) -> list[dict]:
    labels = []
    work_root = Path(tempfile.mkdtemp(prefix="dryundo-fixtures-"))
    for case in CASES:
        case_dir = SUITE / case["id"]
        case_dir.mkdir(parents=True, exist_ok=True)
        (case_dir / "up.sql").write_text(case["up"].strip() + "\n", encoding="utf-8")
        (case_dir / "down.sql").write_text(case["down"].strip() + "\n", encoding="utf-8")
        probe = work_root / case["id"]
        result = dry_run(shop, case["up"], probe)
        rollback = test_rollback(shop, case["up"], case["down"], probe)
        verdict = classify(result["diff"], rollback, None if result["ok"] else result["error"])
        losing = 0 if not result["diff"] else result["diff"]["rows_losing_data"]
        problems = []
        if verdict != case["expected_verdict"]:
            problems.append(f"verdict {verdict} != {case['expected_verdict']}")
        if rollback["status"] != case["expected_rollback"]:
            problems.append(f"rollback {rollback['status']} != {case['expected_rollback']} ({rollback.get('error')})")
        if losing != case["expected_rows_losing_data"]:
            problems.append(f"losing {losing} != {case['expected_rows_losing_data']}")
        expect_column = case.get("expect_column")
        if expect_column and result["diff"]:
            found = [
                item
                for item in result["diff"]["columns_dropped"]
                if item["table"] == expect_column["table"] and item["column"] == expect_column["column"]
            ]
            if not found or found[0]["non_null_lost"] != expect_column["non_null_lost"]:
                problems.append(f"column loss {found} != {expect_column}")
        if case.get("expected_fk_at_least") and result["diff"]:
            if result["diff"]["fk_violations"] < case["expected_fk_at_least"]:
                problems.append(f"fk {result['diff']['fk_violations']}")
        if problems:
            raise SystemExit(f"{case['id']}: " + "; ".join(problems))
        labels.append(
            {
                "id": case["id"],
                "title": case["title"],
                "blurb": case["blurb"],
                "group": case["group"],
                "label": case["label"],
                "expected_verdict": case["expected_verdict"],
                "expected_rollback": case["expected_rollback"],
                "expected_rows_losing_data": case["expected_rows_losing_data"],
                "session_followup": bool(case.get("session_followup")),
            }
        )
        print(f"ok {case['id']:22} {verdict:12} {rollback['status']:12} losing={losing}")
    return labels


def main() -> None:
    SUITE.mkdir(parents=True, exist_ok=True)
    build_shop(SHOP)
    labels = _check(SHOP)
    payload = {
        "database": "shop.db",
        "customers": CUSTOMERS,
        "cases": labels,
    }
    (SUITE / "labels.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    (FIXTURES / "labels.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {SHOP} and {len(labels)} cases")


if __name__ == "__main__":
    main()
