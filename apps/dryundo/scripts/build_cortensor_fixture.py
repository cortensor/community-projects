"""Build fixtures/cortensor.db (Cortensor node/router state DB) and its migration fixture."""

from __future__ import annotations

import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"
CORTENSOR_DB = FIXTURES / "cortensor.db"
CORTENSOR_CASE = FIXTURES / "suite" / "c01-drop-session-state"


def build_cortensor(path: Path = CORTENSOR_DB) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    conn = sqlite3.connect(path)
    try:
        conn.executescript(
            """
            PRAGMA foreign_keys = ON;
            CREATE TABLE miners (
                id INTEGER PRIMARY KEY,
                address TEXT NOT NULL,
                status TEXT NOT NULL,
                stake_cor INTEGER NOT NULL
            );
            CREATE TABLE sessions (
                id INTEGER PRIMARY KEY,
                miner_id INTEGER NOT NULL REFERENCES miners(id),
                task_id TEXT NOT NULL,
                state TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE tasks (
                id INTEGER PRIMARY KEY,
                session_id INTEGER NOT NULL REFERENCES sessions(id),
                prompt_hash TEXT NOT NULL,
                verdict TEXT NOT NULL
            );
            """
        )
        for i in range(1, 13):
            conn.execute(
                "INSERT INTO miners (id, address, status, stake_cor) VALUES (?, ?, ?, ?)",
                (i, f"0x{i:040x}", "active" if i <= 10 else "jailed", 5000 + i * 250),
            )
        states = ["assigned", "inferring", "committing", "verified"]
        for i in range(1, 41):
            conn.execute(
                "INSERT INTO sessions (id, miner_id, task_id, state, updated_at) VALUES (?, ?, ?, ?, ?)",
                (i, ((i - 1) % 12) + 1, f"task-{i:04d}", states[i % len(states)], f"2026-12-19T06:{i % 60:02d}:00Z"),
            )
        for i in range(1, 25):
            conn.execute(
                "INSERT INTO tasks (id, session_id, prompt_hash, verdict) VALUES (?, ?, ?, ?)",
                (i, i, f"sha256:{i:016x}", "consensus_ok"),
            )
        conn.commit()
    finally:
        conn.close()

    CORTENSOR_CASE.mkdir(parents=True, exist_ok=True)
    (CORTENSOR_CASE / "up.sql").write_text(
        "ALTER TABLE sessions DROP COLUMN state;\n",
        encoding="utf-8",
    )
    (CORTENSOR_CASE / "down.sql").write_text(
        "ALTER TABLE sessions ADD COLUMN state TEXT NOT NULL DEFAULT '';\n",
        encoding="utf-8",
    )
    return path


if __name__ == "__main__":
    out = build_cortensor()
    print(f"Built {out} ({out.stat().st_size} bytes)")
