"""Local ledger: file hash <-> skill id <-> SDK version, and drift detection.

The SDK's ``skill list --json`` reports a ``version_hash`` per skill but no
content digest of the source file, so drift ("somebody edited the runbook, did
anybody refresh the skill?") is not answerable from the SDK alone. The ledger
keeps the missing half locally: it stores the file digest, the skill id the SDK
assigned, and a copy of the ingested text so citations can still be verified
against an older version after the file moved on.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Iterable

from .catalog import Document

_SCHEMA = """
CREATE TABLE IF NOT EXISTS versions (
    skill_id TEXT NOT NULL,
    sdk_version TEXT NOT NULL,
    content_sha256 TEXT NOT NULL,
    path TEXT NOT NULL,
    name TEXT NOT NULL,
    text TEXT NOT NULL,
    ingested_at TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (skill_id, sdk_version)
);
CREATE TABLE IF NOT EXISTS files (
    path TEXT PRIMARY KEY,
    skill_id TEXT NOT NULL,
    content_sha256 TEXT NOT NULL,
    sdk_version TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_versions_skill ON versions (skill_id, active);
"""


@dataclass(frozen=True)
class LedgerRow:
    skill_id: str
    sdk_version: str
    content_sha256: str
    path: str
    name: str
    ingested_at: str
    active: bool


@dataclass(frozen=True)
class Drift:
    skill_id: str
    path: str
    recorded_sha256: str
    current_sha256: str

    @property
    def changed(self) -> bool:
        return self.recorded_sha256 != self.current_sha256

    def describe(self) -> str:
        state = "changed" if self.changed else "unchanged"
        return f"{self.skill_id}: {state} on disk (run `runbook-router ingest` to refresh)"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Ledger:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.path))
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "Ledger":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # -- writes ---------------------------------------------------------
    def record_ingest(self, document: Document, sdk_version: str) -> None:
        now = _now()
        with self._conn:
            self._conn.execute(
                "UPDATE versions SET active = 0 WHERE skill_id = ?", (document.skill_id,)
            )
            self._conn.execute(
                """
                INSERT INTO versions (skill_id, sdk_version, content_sha256, path, name, text, ingested_at, active)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1)
                ON CONFLICT(skill_id, sdk_version) DO UPDATE SET
                    content_sha256 = excluded.content_sha256,
                    path = excluded.path,
                    name = excluded.name,
                    text = excluded.text,
                    ingested_at = excluded.ingested_at,
                    active = 1
                """,
                (
                    document.skill_id,
                    sdk_version,
                    document.sha256,
                    document.path,
                    document.name,
                    document.text,
                    now,
                ),
            )
            self._conn.execute(
                """
                INSERT INTO files (path, skill_id, content_sha256, sdk_version, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(path) DO UPDATE SET
                    skill_id = excluded.skill_id,
                    content_sha256 = excluded.content_sha256,
                    sdk_version = excluded.sdk_version,
                    updated_at = excluded.updated_at
                """,
                (document.path, document.skill_id, document.sha256, sdk_version, now),
            )

    def forget(self, skill_id: str) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM versions WHERE skill_id = ?", (skill_id,))
            self._conn.execute("DELETE FROM files WHERE skill_id = ?", (skill_id,))

    # -- reads ----------------------------------------------------------
    def rows(self, *, active_only: bool = False) -> list[LedgerRow]:
        query = "SELECT * FROM versions"
        if active_only:
            query += " WHERE active = 1"
        query += " ORDER BY skill_id, ingested_at"
        return [
            LedgerRow(
                skill_id=row["skill_id"],
                sdk_version=row["sdk_version"],
                content_sha256=row["content_sha256"],
                path=row["path"],
                name=row["name"],
                ingested_at=row["ingested_at"],
                active=bool(row["active"]),
            )
            for row in self._conn.execute(query)
        ]

    def active_version(self, skill_id: str) -> LedgerRow | None:
        row = self._conn.execute(
            "SELECT * FROM versions WHERE skill_id = ? AND active = 1 ORDER BY ingested_at DESC LIMIT 1",
            (skill_id,),
        ).fetchone()
        if row is None:
            return None
        return LedgerRow(
            skill_id=row["skill_id"],
            sdk_version=row["sdk_version"],
            content_sha256=row["content_sha256"],
            path=row["path"],
            name=row["name"],
            ingested_at=row["ingested_at"],
            active=bool(row["active"]),
        )

    def documents(self) -> dict[tuple[str, str], Document]:
        """All stored versions, keyed by ``(skill_id, sdk_version)`` and active alias."""

        out: dict[tuple[str, str], Document] = {}
        for row in self._conn.execute("SELECT * FROM versions"):
            document = Document(
                skill_id=row["skill_id"],
                name=row["name"],
                path=row["path"],
                text=row["text"],
                sha256=row["content_sha256"],
            )
            out[(row["skill_id"], row["sdk_version"])] = document
            if row["active"]:
                out[(row["skill_id"], "*")] = document
        return out

    def drift(self, documents: Iterable[Document]) -> list[Drift]:
        out: list[Drift] = []
        for document in documents:
            row = self._conn.execute(
                "SELECT * FROM versions WHERE skill_id = ? AND active = 1 ORDER BY ingested_at DESC LIMIT 1",
                (document.skill_id,),
            ).fetchone()
            if row is None:
                out.append(Drift(document.skill_id, document.path, "", document.sha256))
                continue
            out.append(
                Drift(
                    skill_id=document.skill_id,
                    path=document.path,
                    recorded_sha256=row["content_sha256"],
                    current_sha256=document.sha256,
                )
            )
        return out

    def as_table(self) -> str:
        rows = self.rows(active_only=True)
        width_id = max([len("skill_id")] + [len(row.skill_id) for row in rows])
        width_ver = max([len("skill_version")] + [len(row.sdk_version) for row in rows])
        lines = [
            f"{'skill_id'.ljust(width_id)}  {'skill_version'.ljust(width_ver)}  sha256"
        ]
        for row in rows:
            lines.append(
                f"{row.skill_id.ljust(width_id)}  {row.sdk_version.ljust(width_ver)}  {row.content_sha256[:12]}"
            )
        return "\n".join(lines)


def ledger_json(ledger: Ledger) -> dict:
    return {
        "path": str(ledger.path),
        "versions": [
            {
                "skill_id": row.skill_id,
                "skill_version": row.sdk_version,
                "content_sha256": row.content_sha256,
                "path": row.path,
                "active": row.active,
                "ingested_at": row.ingested_at,
            }
            for row in ledger.rows()
        ],
    }


def dumps(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2)
