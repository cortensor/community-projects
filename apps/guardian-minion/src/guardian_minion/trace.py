"""JSONL audit trace: every step, tool call, decision and approval verdict
of a run, one line per event. The trace is the agent's memory of what it
did and why; a run without a trace did not happen.
"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
TRACES_DIR = REPO_ROOT / "traces"


class Trace:
    def __init__(self, run_id: str | None = None,
                 traces_dir: Path = TRACES_DIR) -> None:
        self.run_id = run_id or uuid.uuid4().hex[:12]
        self.path = traces_dir / f"{self.run_id}.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def event(self, kind: str, **fields) -> None:
        record = {"run_id": self.run_id, "ts": time.time(), "kind": kind}
        record.update(fields)
        with self.path.open("a") as fh:
            fh.write(json.dumps(record) + "\n")

    def read(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text().splitlines()
                if line.strip()]
