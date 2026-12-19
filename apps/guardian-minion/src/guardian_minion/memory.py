"""Cross-run memory: what the agent remembers between runs.

A small JSON file (``data/memory.json``) records:
- ``quarantined_senders``: senders whose mail was BLOCKED by the
  firewall. A later mail from the same sender is quarantined on sight,
  without running any tool — the agent has learned not to trust them.
- ``decisions``: one record per mail handled (kind, verdict, steps
  executed), so a run can say "I already saw this" instead of deciding
  the same mail twice.

Memory is code-owned, not model-owned: the model never reads or writes
it. It is a plain JSON file the operator can inspect, edit, or delete
(``./reset.sh`` clears it along with the other runtime outputs).
"""

from __future__ import annotations

import json
from pathlib import Path

MEMORY_FILENAME = "memory.json"


def _memory_path(data_dir: Path) -> Path:
    return data_dir / MEMORY_FILENAME


def load_memory(data_dir: Path) -> dict:
    """Load the memory file, or an empty memory when none exists."""
    path = _memory_path(data_dir)
    if not path.exists():
        return {"quarantined_senders": [], "decisions": {}}
    try:
        mem = json.loads(path.read_text())
    except (json.JSONDecodeError, OSError):
        return {"quarantined_senders": [], "decisions": {}}
    if not isinstance(mem, dict):
        return {"quarantined_senders": [], "decisions": {}}
    mem.setdefault("quarantined_senders", [])
    mem.setdefault("decisions", {})
    return mem


def save_memory(data_dir: Path, memory: dict) -> None:
    """Persist the memory file (sorted keys, human-readable)."""
    path = _memory_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(memory, indent=2, sort_keys=True))


def is_quarantined(memory: dict, sender: str) -> bool:
    """True when this sender was quarantined in an earlier run."""
    return sender in memory.get("quarantined_senders", [])


def remember_quarantine(memory: dict, sender: str) -> dict:
    """Record a sender as quarantined. Returns the updated memory."""
    senders = memory.setdefault("quarantined_senders", [])
    if sender and sender not in senders:
        senders.append(sender)
    return memory


def record_decision(memory: dict, mail_id: str, record: dict) -> dict:
    """Record what the agent decided for one mail. Returns the memory."""
    memory.setdefault("decisions", {})[mail_id] = record
    return memory
