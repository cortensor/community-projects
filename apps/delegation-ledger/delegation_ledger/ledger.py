"""SQLite receipt ledger with a SHA-256 hash chain.

Each filed receipt stores the hash of the previous receipt, so editing
or deleting an old entry breaks verification of every later entry.
The proof hash covers the task, the brief, the tool log, the provider
route, and the human decision.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path

GENESIS = "0" * 64

SCHEMA = """
CREATE TABLE IF NOT EXISTS receipts (
    id TEXT PRIMARY KEY,
    created_at REAL NOT NULL,
    task TEXT NOT NULL,
    route TEXT NOT NULL,
    model TEXT NOT NULL,
    session_id TEXT,
    run_id TEXT,
    brief_json TEXT NOT NULL,
    tool_log_json TEXT NOT NULL,
    signals_json TEXT NOT NULL,
    stats_json TEXT NOT NULL,
    decision TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    proof_hash TEXT NOT NULL,
    replay_of TEXT
);
CREATE INDEX IF NOT EXISTS idx_receipts_created ON receipts(created_at DESC);
"""


def proof_hash(payload: dict, prev_hash: str) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256((prev_hash + "\n" + canonical).encode("utf-8")).hexdigest()


class Ledger:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    def _payload(self, row: dict) -> dict:
        return {
            "task": row["task"], "route": row["route"], "model": row["model"],
            "session_id": row["session_id"], "run_id": row["run_id"],
            "brief": json.loads(row["brief_json"]),
            "tool_log": json.loads(row["tool_log_json"]),
            "signals": json.loads(row["signals_json"]),
            "decision": row["decision"], "replay_of": row["replay_of"],
        }

    def file_receipt(self, *, task, route, model, session_id, run_id, brief,
                     tool_log, signals, stats, decision, replay_of=None) -> dict:
        if decision not in ("approved", "rejected"):
            raise ValueError("decision must be approved or rejected")
        with self._lock:
            last = self._conn.execute(
                "SELECT proof_hash FROM receipts ORDER BY created_at DESC, rowid DESC LIMIT 1"
            ).fetchone()
            prev = last["proof_hash"] if last else GENESIS
            row = {
                "id": uuid.uuid4().hex[:12], "created_at": time.time(),
                "task": task, "route": route, "model": model,
                "session_id": session_id, "run_id": run_id,
                "brief_json": json.dumps(brief, ensure_ascii=False),
                "tool_log_json": json.dumps(tool_log, ensure_ascii=False),
                "signals_json": json.dumps(signals, ensure_ascii=False),
                "stats_json": json.dumps(stats, ensure_ascii=False),
                "decision": decision, "prev_hash": prev, "replay_of": replay_of,
            }
            row["proof_hash"] = proof_hash(self._payload(row), prev)
            cols = ", ".join(row)
            marks = ", ".join("?" for _ in row)
            self._conn.execute(f"INSERT INTO receipts ({cols}) VALUES ({marks})",
                               tuple(row.values()))
            self._conn.commit()
            return self.get(row["id"])

    def get(self, receipt_id: str) -> dict | None:
        row = self._conn.execute("SELECT * FROM receipts WHERE id = ?",
                                 (receipt_id,)).fetchone()
        return self._present(row) if row else None

    def list(self, query: str = "", decision: str = "", limit: int = 50) -> list[dict]:
        sql = "SELECT * FROM receipts WHERE 1=1"
        args: list = []
        if query:
            sql += " AND (task LIKE ? OR brief_json LIKE ?)"
            args += [f"%{query}%", f"%{query}%"]
        if decision in ("approved", "rejected"):
            sql += " AND decision = ?"
            args.append(decision)
        sql += " ORDER BY created_at DESC, rowid DESC LIMIT ?"
        args.append(max(1, min(limit, 200)))
        return [self._present(r) for r in self._conn.execute(sql, args)]

    def search_text(self, query: str, limit: int = 5) -> list[dict]:
        words = [w for w in query.replace(",", " ").split() if len(w) > 3][:6]
        if not words:
            return self.list(limit=limit)
        seen, out = set(), []
        for word in words:
            for row in self.list(query=word, limit=limit):
                if row["id"] not in seen:
                    seen.add(row["id"])
                    out.append(row)
        return out[:limit]

    def verify_chain(self) -> dict:
        rows = self._conn.execute(
            "SELECT * FROM receipts ORDER BY created_at ASC, rowid ASC").fetchall()
        prev, checked = GENESIS, 0
        for row in rows:
            row = dict(row)
            if row["prev_hash"] != prev:
                return {"ok": False, "checked": checked, "broken_at": row["id"],
                        "reason": "prev_hash does not match the previous receipt"}
            if proof_hash(self._payload(row), prev) != row["proof_hash"]:
                return {"ok": False, "checked": checked, "broken_at": row["id"],
                        "reason": "proof_hash does not match the stored contents"}
            prev = row["proof_hash"]
            checked += 1
        return {"ok": True, "checked": checked, "head": prev}

    def count(self) -> int:
        return self._conn.execute("SELECT COUNT(*) FROM receipts").fetchone()[0]

    @staticmethod
    def _present(row) -> dict:
        row = dict(row)
        for key in ("brief", "tool_log", "signals", "stats"):
            row[key] = json.loads(row.pop(f"{key}_json"))
        return row
