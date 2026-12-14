from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openminion import tool

TRACKED_FIELDS = ("title", "platform", "reward_usd", "deadline", "competition", "status", "notes")


def _read_json_file(path: str, default: Any) -> Any:
    p = Path(path).expanduser()
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def _write_json_file(path: str, value: Any) -> None:
    p = Path(path).expanduser()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def load_feed_items(feed_path: str) -> list[dict[str, Any]]:
    raw = _read_json_file(feed_path, [])
    if isinstance(raw, dict):
        raw = raw.get("items", [])
    items: list[dict[str, Any]] = []
    for entry in raw:
        if not isinstance(entry, dict) or not entry.get("id"):
            continue
        item = {
            "id": str(entry.get("id", "")),
            "title": str(entry.get("title", "")),
            "platform": str(entry.get("platform", "unknown")),
            "reward_usd": float(entry.get("reward_usd", 0) or 0),
            "url": str(entry.get("url", "")),
            "deadline": str(entry.get("deadline", "")),
            "competition": int(entry.get("competition", 0) or 0),
            "status": str(entry.get("status", "open")),
            "notes": str(entry.get("notes", "")),
        }
        items.append(item)
    return sorted(items, key=lambda item: item["id"])


def diff_items(current: list[dict[str, Any]], previous: list[dict[str, Any]]) -> dict[str, Any]:
    current_by_id = {item["id"]: item for item in current}
    previous_by_id = {item["id"]: item for item in previous}
    new_items = [current_by_id[item_id] for item_id in sorted(current_by_id.keys() - previous_by_id.keys())]
    removed_ids = sorted(previous_by_id.keys() - current_by_id.keys())
    changed: list[dict[str, Any]] = []
    for item_id in sorted(current_by_id.keys() & previous_by_id.keys()):
        before = previous_by_id[item_id]
        after = current_by_id[item_id]
        field_changes = {
            field: {"before": before.get(field), "after": after.get(field)}
            for field in TRACKED_FIELDS
            if before.get(field) != after.get(field)
        }
        if field_changes:
            changed.append({"id": item_id, "title": after.get("title", ""), "fields": field_changes})
    return {
        "current_count": len(current),
        "previous_count": len(previous),
        "new_items": new_items,
        "changed_items": changed,
        "removed_ids": removed_ids,
    }


def save_snapshot(state_path: str, items: list[dict[str, Any]]) -> None:
    payload = {
        "version": 1,
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "items": items,
    }
    _write_json_file(state_path, payload)


def load_snapshot_items(state_path: str) -> list[dict[str, Any]]:
    payload = _read_json_file(state_path, {"items": []})
    if isinstance(payload, list):
        return payload
    return list(payload.get("items", []))


@tool(min_scope="READ_ONLY", idempotent=True)
def load_opportunity_feed(feed_path: str) -> str:
    """Load the current JSON opportunity feed and return compact deterministic JSON."""
    items = load_feed_items(feed_path)
    return json.dumps({"count": len(items), "items": items}, ensure_ascii=False, sort_keys=True)


@tool(min_scope="READ_ONLY", idempotent=True)
def diff_against_snapshot(feed_path: str, state_path: str) -> str:
    """Compare the current feed with the last saved snapshot and return new/changed/removed entries."""
    current = load_feed_items(feed_path)
    previous = load_snapshot_items(state_path)
    return json.dumps(diff_items(current, previous), ensure_ascii=False, sort_keys=True)


@tool(idempotent=False)
def queue_human_action(action_draft: str, queue_path: str) -> str:
    """Queue one operator-approved follow-up action as a local JSONL record."""
    if not action_draft.strip():
        return "not queued: empty action draft"
    path = Path(queue_path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "queued_at": datetime.now(timezone.utc).isoformat(),
        "action_draft": action_draft.strip(),
        "approval": "approved-by-callback",
    }
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    return f"queued action in {path}"
