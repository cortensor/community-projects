"""Diagnostics logger for OpenMinion SDK + Cortensor Portal runs."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DIAG_PATH = Path("output/diagnostics.jsonl")


def log_run(record: dict[str, Any]) -> None:
    DIAG_PATH.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "ts_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        **record,
    }
    with DIAG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def load_runs(limit: int = 20) -> list[dict[str, Any]]:
    if not DIAG_PATH.exists():
        return []
    lines = DIAG_PATH.read_text(encoding="utf-8").splitlines()
    out: list[dict[str, Any]] = []
    for line in lines[-limit:]:
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return out
