"""Cross-session duplicate memory (SQLite).

Evidence-mining competitions reject near-duplicates of earlier submissions,
so EvidenceDesk remembers every claim it has verified. A repeat claim in a
later process/run is flagged before any model tokens are spent on it.
"""
from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .grounding import tokens
from .models import DuplicateCheck

DUPLICATE_THRESHOLD = 0.8
MEDIUM_THRESHOLD = 0.55


def claim_fingerprint(claim: str) -> str:
    normalised = " ".join(sorted(tokens(claim)))
    return hashlib.sha256(normalised.encode()).hexdigest()


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


class ClaimMemory:
    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path)
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS claims (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fingerprint TEXT NOT NULL,
                claim TEXT NOT NULL,
                verdict TEXT NOT NULL,
                source_ids TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "ClaimMemory":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def check_duplicate(self, claim: str) -> DuplicateCheck:
        claim_tokens = tokens(claim)
        best_similarity = 0.0
        best_row = None
        for row in self._conn.execute(
            "SELECT claim, verdict FROM claims ORDER BY id"
        ):
            similarity = jaccard(claim_tokens, tokens(row[0]))
            if similarity > best_similarity:
                best_similarity, best_row = similarity, row
        if best_row is None:
            return DuplicateCheck()
        risk = (
            "high" if best_similarity >= DUPLICATE_THRESHOLD
            else "medium" if best_similarity >= MEDIUM_THRESHOLD
            else "low"
        )
        return DuplicateCheck(
            is_duplicate=best_similarity >= DUPLICATE_THRESHOLD,
            similarity=round(best_similarity, 3),
            matched_claim=best_row[0] if risk != "low" else None,
            matched_verdict=best_row[1] if risk != "low" else None,
            risk=risk,
        )

    def record(self, claim: str, verdict: str, source_ids: list[str]) -> None:
        self._conn.execute(
            "INSERT INTO claims (fingerprint, claim, verdict, source_ids, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (
                claim_fingerprint(claim),
                claim,
                verdict,
                ",".join(source_ids),
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        self._conn.commit()

    def count(self) -> int:
        return self._conn.execute("SELECT COUNT(*) FROM claims").fetchone()[0]
