from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from hallmarked.canon import canonical_json, sha256_hex

GENESIS = "0" * 64


def _record_hash(record: dict) -> str:
    return sha256_hex(canonical_json({k: v for k, v in record.items() if k != "hash"}))


@dataclass
class LedgerProblem:
    seq: int
    detail: str


def read_ledger(path: Path) -> list[dict]:
    """Read ledger lines as dicts, skipping blank lines.

    Raises ValueError naming the 1-based line number if a non-blank line is
    not a JSON object.
    """
    records: list[dict] = []
    with open(path, encoding="utf-8") as f:
        for lineno, line in enumerate(f, start=1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError as e:
                raise ValueError(f"{path}: line {lineno} is not valid JSON: {e}") from e
            if not isinstance(rec, dict):
                raise ValueError(f"{path}: line {lineno} is not a JSON object")
            records.append(rec)
    return records


def check_chain(records: list[dict]) -> list[LedgerProblem]:
    """Report seq, prev-link and hash problems; seq is the list index when the record's own is wrong."""
    problems: list[LedgerProblem] = []
    prev_hash = GENESIS
    for i, rec in enumerate(records):
        if not isinstance(rec, dict):
            problems.append(LedgerProblem(i, "record is not an object"))
            prev_hash = None
            continue
        seq = rec.get("seq")
        if seq != i or isinstance(seq, bool):
            problems.append(LedgerProblem(i, f"seq is {seq!r}, expected {i}"))
        if rec.get("prev") != prev_hash:
            problems.append(LedgerProblem(i, f"prev {rec.get('prev')!r} does not match previous record hash"))
        try:
            expected = _record_hash(rec)
        except (TypeError, ValueError):
            expected = None
        if rec.get("hash") != expected:
            problems.append(LedgerProblem(i, "stored hash does not match recomputed hash"))
        h = rec.get("hash")
        prev_hash = h if isinstance(h, str) else None
    return problems


class Ledger:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._head = GENESIS
        self._next_seq = 0
        if self.path.exists():
            records = read_ledger(self.path)
            if records:
                self._head = records[-1]["hash"]
                self._next_seq = len(records)
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.touch()

    @property
    def head(self) -> str:
        return self._head

    def append(self, kind: str, *, path: str | None = None,
               sha256: str | None = None, data: dict | None = None) -> dict:
        record: dict[str, Any] = {
            "seq": self._next_seq,
            "ts": datetime.now(timezone.utc).isoformat(),
            "kind": kind,
            "path": path,
            "sha256": sha256,
            "data": data if data is not None else {},
            "prev": self._head,
        }
        record["hash"] = _record_hash(record)
        line = canonical_json(record).decode("utf-8") + "\n"
        with open(self.path, "a", encoding="utf-8", newline="\n") as f:
            f.write(line)
            f.flush()
        self._head = record["hash"]
        self._next_seq += 1
        return record
