"""App-owned briefing store: one JSON object per line (JSONL).

The store is the agent's long-term memory of its own past verdicts. The
``recall_briefings`` tool reads it so each new briefing can state what
changed versus the previous run. OpenMinion session continuity is the
short-term memory; this file is the durable record.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_STORE_DIR = Path("briefings")
STORE_FILENAME = "briefings.jsonl"


def store_path(store_dir: Path | str = DEFAULT_STORE_DIR) -> Path:
    return Path(store_dir) / STORE_FILENAME


def append_briefing(record: dict[str, Any], store_dir: Path | str = DEFAULT_STORE_DIR) -> Path:
    path = store_path(store_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    stamped = {"saved_at": datetime.now(timezone.utc).isoformat(), **record}
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(stamped) + "\n")
    return path


def read_briefings(
    limit: int = 3, store_dir: Path | str = DEFAULT_STORE_DIR
) -> list[dict[str, Any]]:
    """Return up to ``limit`` most recent briefings, newest first."""
    path = store_path(store_dir)
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            records.append(parsed)
    return list(reversed(records[-limit:])) if limit > 0 else []


def summarize_change(
    current_regime: str, previous: list[dict[str, Any]]
) -> str:
    """One-line change note versus the most recent stored briefing."""
    if not previous:
        return "First briefing on record; no prior verdict to compare."
    last = previous[0]
    last_regime = str(last.get("regime") or "unknown")
    last_when = str(last.get("saved_at") or last.get("generated_at") or "earlier")
    if last_regime == current_regime:
        return f"Regime unchanged versus the previous briefing ({last_regime}, {last_when})."
    return (
        f"Regime changed: {last_regime} ({last_when}) -> {current_regime}. "
        "Treat the flip as provisional until the next run confirms it."
    )
