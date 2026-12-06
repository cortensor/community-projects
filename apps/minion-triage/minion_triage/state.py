"""A small triage ledger so repeat runs only report what is new."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class TriageState:
    """Reads and writes ``state/seen.json`` next to the project."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.data: dict[str, Any] = {"version": 1, "runs": [], "issues": {}}
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self.data.update(loaded)
            except (OSError, json.JSONDecodeError):
                # A corrupt ledger must not stop a run; start a new one.
                pass

    @property
    def seen_numbers(self) -> set[int]:
        return {int(number) for number in (self.data.get("issues") or {})}

    def last_run(self) -> dict[str, Any] | None:
        runs = self.data.get("runs") or []
        return runs[-1] if runs else None

    def summary_for_model(self) -> str:
        last = self.last_run()
        if not last:
            return json.dumps(
                {
                    "previous_runs": 0,
                    "note": "This is the first triage run: every open issue is new.",
                }
            )
        recent = sorted(
            (self.data.get("issues") or {}).items(),
            key=lambda item: item[1].get("last_seen", ""),
            reverse=True,
        )[:5]
        return json.dumps(
            {
                "previous_runs": len(self.data.get("runs") or []),
                "last_run_at": last.get("at"),
                "last_run_issues": last.get("numbers", []),
                "last_verdicts": [
                    {
                        "number": int(number),
                        "kind": entry.get("kind"),
                        "severity": entry.get("severity"),
                    }
                    for number, entry in recent
                ],
            },
            ensure_ascii=False,
        )

    def record(self, report: dict[str, Any], *, repo: str) -> None:
        stamp = _now()
        numbers: list[int] = []
        for item in report.get("issues") or []:
            number = int(item.get("number", 0))
            if not number:
                continue
            numbers.append(number)
            previous = self.data.setdefault("issues", {}).get(str(number), {})
            previous.update(
                {
                    "kind": item.get("kind"),
                    "severity": item.get("severity"),
                    "last_seen": stamp,
                    "times_seen": int(previous.get("times_seen", 0)) + 1,
                }
            )
            self.data["issues"][str(number)] = previous
        self.data.setdefault("runs", []).append(
            {"at": stamp, "repo": repo, "numbers": numbers, "top_priority": report.get("top_priority")}
        )
        self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle, temp_name = tempfile.mkstemp(dir=str(self.path.parent), suffix=".json")
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(self.data, stream, ensure_ascii=False, indent=1)
        os.replace(temp_name, self.path)
