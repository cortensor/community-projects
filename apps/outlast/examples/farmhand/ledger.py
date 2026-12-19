"""The farm's facts, its ledger, the rules that ask for the owner, and the totals.

Everything here is code over SQLite rows. No model writes to these tables and no total is
taken from a model: mortality, cash and what each customer owes are sums over the ledger.
The tables live in the same SQLite file as the Outlast job store, so a report's rows and
the receipt that says "this job has written" commit together.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from examples.farmhand.reading import ReportDraft, canonical, naira

SCHEMA = """
CREATE TABLE IF NOT EXISTS farm_pens (pen INTEGER PRIMARY KEY, birds INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS farm_customers (name TEXT PRIMARY KEY COLLATE NOCASE);
CREATE TABLE IF NOT EXISTS farm_settings (key TEXT PRIMARY KEY, value INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS farm_ledger (
    id INTEGER PRIMARY KEY,
    job_key TEXT NOT NULL,
    seq INTEGER NOT NULL,
    day TEXT NOT NULL,
    kind TEXT NOT NULL,
    pen INTEGER,
    quantity INTEGER,
    unit_price INTEGER,
    amount INTEGER,
    customer TEXT COLLATE NOCASE,
    paid INTEGER,
    reading TEXT NOT NULL,
    reporter TEXT,
    recorded_at REAL NOT NULL,
    UNIQUE (job_key, seq)
);
"""

# A made-up farm for the demo and the tests: four pens of layers, four regular customers
# and the usual price of a crate of eggs. A real farm's facts replace these rows.
DEFAULT_FARM = {
    "pens": {1: 2000, 2: 2000, 3: 1800, 4: 1500},
    "customers": ("Mama Tunde", "Alhaji Musa", "Iya Bose", "Chinedu"),
    "price": (4500, 5500),
}
DEATHS_ALWAYS_ALLOWED = 5  # deaths in one pen in one report that never ask for the owner


@dataclass(frozen=True)
class Facts:
    pens: dict[int, int]
    customers: frozenset[str]  # lower case
    price_low: int
    price_high: int


def _squash(name: str) -> str:
    return " ".join(name.lower().split())


def set_up(conn: sqlite3.Connection, farm: dict | None = None) -> None:
    """Create the tables and, the first time only, put the farm's facts in them."""
    farm = farm or DEFAULT_FARM
    conn.executescript(SCHEMA)
    with conn:
        if conn.execute("SELECT count(*) FROM farm_pens").fetchone()[0] == 0:
            conn.executemany("INSERT INTO farm_pens VALUES (?, ?)", sorted(farm["pens"].items()))
            conn.executemany("INSERT INTO farm_customers VALUES (?)", [(n,) for n in farm["customers"]])
            low, high = farm["price"]
            conn.executemany("INSERT INTO farm_settings VALUES (?, ?)", [("price_low", low), ("price_high", high)])


def facts(conn: sqlite3.Connection) -> Facts:
    settings = dict(conn.execute("SELECT key, value FROM farm_settings").fetchall())
    return Facts(
        pens=dict(conn.execute("SELECT pen, birds FROM farm_pens").fetchall()),
        customers=frozenset(_squash(row[0]) for row in conn.execute("SELECT name FROM farm_customers")),
        price_low=settings["price_low"],
        price_high=settings["price_high"],
    )


def _daily_deaths(conn: sqlite3.Connection, pen: int, day: str) -> float:
    """Average deaths a day in `pen` over the seven days before `day`."""
    end = date.fromisoformat(day)
    start = (end - timedelta(days=7)).isoformat()
    total = conn.execute(
        "SELECT coalesce(sum(quantity), 0) FROM farm_ledger "
        "WHERE kind = 'mortality' AND pen = ? AND day >= ? AND day < ?",
        (pen, start, day),
    ).fetchone()[0]
    return total / 7


def _owed(conn: sqlite3.Connection, customer: str) -> int:
    row = conn.execute(
        "SELECT coalesce(sum(CASE WHEN kind = 'sale' AND paid = 0 THEN amount ELSE 0 END), 0) - "
        "coalesce(sum(CASE WHEN kind = 'payment' THEN amount ELSE 0 END), 0) "
        "FROM farm_ledger WHERE customer = ?",
        (_squash(customer),),
    ).fetchone()
    return row[0]


def anomalies(draft: ReportDraft, conn: sqlite3.Connection, day: str) -> list[str]:
    """What in this reading the owner should see before it is recorded. Empty for an
    ordinary report. `conn` is only read."""
    known = facts(conn)
    found = []
    for event in (canonical(e) for e in draft.events):
        if event.pen is not None and event.pen not in known.pens:
            found.append(f"pen {event.pen} is not a pen on this farm")
        elif event.kind == "mortality" and event.count is not None:
            usual = _daily_deaths(conn, event.pen, day)
            if event.count > known.pens[event.pen]:
                found.append(
                    f"{event.count} birds reported dead in pen {event.pen}, which holds {known.pens[event.pen]}"
                )
            elif event.count > max(DEATHS_ALWAYS_ALLOWED, 2 * usual):
                found.append(
                    f"{event.count} birds died in pen {event.pen}; "
                    f"its average over the last 7 days is {usual:.1f} a day"
                )
        if event.kind == "sale" and event.unit_price is not None:
            if not known.price_low <= event.unit_price <= known.price_high:
                found.append(
                    f"{naira(event.unit_price)} a crate is outside the usual "
                    f"{naira(known.price_low)} to {naira(known.price_high)}"
                )
        if event.customer and _squash(event.customer) not in known.customers:
            found.append(f"'{event.customer}' is not a known customer")
        elif event.kind == "payment" and event.customer and event.amount is not None:
            owes = _owed(conn, event.customer)
            if event.amount > owes:
                found.append(f"{event.customer} paid {naira(event.amount)} but owes {naira(owes)}")
    return found


def rows_for(
    job_key: str, draft: ReportDraft, *, day: str, reading: str, reporter: str | None, at: float
) -> list[tuple]:
    """The ledger rows of one report, one per event, in the order `write` inserts them."""
    rows = []
    for seq, event in enumerate(canonical(e) for e in draft.events):
        quantity = {"mortality": event.count, "feed": event.bags}.get(event.kind, event.crates)
        amount = event.amount
        if event.kind == "sale":
            amount = event.crates * event.unit_price  # computed here, never taken from a model
        paid = None if event.paid is None else int(event.paid)
        rows.append((
            job_key, seq, day, event.kind, event.pen, quantity, event.unit_price, amount,
            event.customer, paid, reading, reporter, at,
        ))
    return rows


def write(conn: sqlite3.Connection, rows: list[tuple]) -> int:
    """Insert one report's rows, and its customers if they are new. Only statements: the
    caller owns the transaction. UNIQUE (job_key, seq) refuses a second write of a report."""
    conn.executemany(
        "INSERT INTO farm_ledger (job_key, seq, day, kind, pen, quantity, unit_price, amount, "
        "customer, paid, reading, reporter, recorded_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    conn.executemany(
        "INSERT OR IGNORE INTO farm_customers VALUES (?)", [(row[8],) for row in rows if row[8]]
    )
    return len(rows)


def today(conn: sqlite3.Connection, day: str) -> dict:
    """The day's totals, summed from the ledger."""

    def one(sql: str) -> int:
        return conn.execute(sql, (day,)).fetchone()[0]

    where = "FROM farm_ledger WHERE day = ?"
    return {
        "day": day,
        "reports": one(f"SELECT count(DISTINCT job_key) {where}"),
        "single_read": one(f"SELECT count(DISTINCT job_key) {where} AND reading = 'single_read'"),
        "birds_died": dict(conn.execute(
            f"SELECT pen, sum(quantity) {where} AND kind = 'mortality' GROUP BY pen ORDER BY pen", (day,)
        ).fetchall()),
        "bags_of_feed": one(f"SELECT coalesce(sum(quantity), 0) {where} AND kind = 'feed'"),
        "crates_collected": one(f"SELECT coalesce(sum(quantity), 0) {where} AND kind = 'collection'"),
        "crates_sold": one(f"SELECT coalesce(sum(quantity), 0) {where} AND kind = 'sale'"),
        "sales": one(f"SELECT coalesce(sum(amount), 0) {where} AND kind = 'sale'"),
        "cash_in": one(
            f"SELECT coalesce(sum(amount), 0) {where} AND (kind = 'payment' OR (kind = 'sale' AND paid = 1))"
        ),
        "credit_given": one(f"SELECT coalesce(sum(amount), 0) {where} AND kind = 'sale' AND paid = 0"),
    }


def owing(conn: sqlite3.Connection) -> dict[str, int]:
    """What each customer owes: credit sales minus payments, for those who owe anything."""
    rows = conn.execute(
        "SELECT min(customer), "
        "sum(CASE WHEN kind = 'sale' AND paid = 0 THEN amount ELSE 0 END) - "
        "sum(CASE WHEN kind = 'payment' THEN amount ELSE 0 END) AS owes "
        "FROM farm_ledger WHERE customer IS NOT NULL GROUP BY customer COLLATE NOCASE "
        "HAVING owes != 0 ORDER BY 1"
    ).fetchall()
    return {name: owes for name, owes in rows}


def render_today(totals: dict, debts: dict[str, int]) -> str:
    """The day's summary in plain words. Every number in it is from `today` and `owing`."""
    died = totals["birds_died"]
    pens = f" ({', '.join(f'pen {pen}: {n}' for pen, n in died.items())})" if died else ""
    owed = f" ({', '.join(f'{name} {naira(owes)}' for name, owes in debts.items())})" if debts else ""
    lines = [
        f"{totals['day']}: {totals['reports']} reports recorded"
        + (f", {totals['single_read']} of them on one reading only" if totals["single_read"] else ""),
        f"birds died: {sum(died.values())}{pens}",
        f"feed used: {totals['bags_of_feed']} bags",
        f"eggs: {totals['crates_collected']} crates collected, {totals['crates_sold']} sold",
        f"sales: {naira(totals['sales'])}; cash in: {naira(totals['cash_in'])}; "
        f"sold on credit: {naira(totals['credit_given'])}",
        f"owed to the farm: {naira(sum(debts.values()))}{owed}",
    ]
    return "\n".join(lines)
