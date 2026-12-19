"""The sender side as a real process: an outbox and its deliverer.

usage: field_proc.py <dir>
env:   OFFICE_URL, OFFICE_TOKEN, OUTLAST_CLOCK_SPEED,
       SENDER (default farm.field), LIVE_VIEW=1, CALL_TIMEOUT_MS (default 1500),
       OUTLAST_CRASH_AT / OUTLAST_CRASH_HIT  deliverer crash points
Tests add rows by opening the same outbox file. Every callback is appended to
<dir>/callbacks.jsonl, so a test can see what the owner would have been told.
"""

import json
import os
import sys
from pathlib import Path

from outlast.a2a_adapter import A2AClient
from outlast.deliverer import Deliverer
from outlast.outbox import Outbox

root = Path(sys.argv[1])
root.mkdir(parents=True, exist_ok=True)
sender = os.environ.get("SENDER", "farm.field")
outbox = Outbox(root / "outbox.db", sender=sender)
client = A2AClient(os.environ["OFFICE_URL"], os.environ["OFFICE_TOKEN"], from_agent=sender,
                   to_agent="farm.office", timeout_ms=int(os.environ.get("CALL_TIMEOUT_MS", "1500")))


def note(kind: str, job_key: str, state: str, result=None) -> None:
    with open(root / "callbacks.jsonl", "a") as out:
        out.write(json.dumps({"kind": kind, "job_key": job_key, "state": state, "result": result}) + "\n")
        out.flush()
        os.fsync(out.fileno())


deliverer = Deliverer(
    outbox, client, live_view=os.environ.get("LIVE_VIEW") == "1", tick_interval=0.02,
    on_final=lambda key, outcome: note("final", key, outcome.state, outcome.result),
    on_attention=lambda key, state: note("attention", key, state),
)
print("ready", flush=True)
deliverer.run_forever()
