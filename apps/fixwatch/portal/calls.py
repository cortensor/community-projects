"""Print every model call a Portal run made, from the OpenMinion telemetry of one home: time, size, result."""
import json
import sqlite3
import sys

c = sqlite3.connect(f"file:{sys.argv[1]}/.openminion/telemetry/telemetry.db?mode=ro", uri=True)
for ts, kind, data in c.execute("select timestamp, event_type, data from events order by id"):
    if "llm" in kind or "provider" in kind or "reject" in kind:
        print(ts, kind, (data or "")[:int(sys.argv[2]) if len(sys.argv) > 2 else 400])
