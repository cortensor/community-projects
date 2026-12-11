"""S4 worker: one Agent turn in its own process with its own OPENMINION_HOME."""
import argparse
import json
import os
import subprocess
import sys
import time

p = argparse.ArgumentParser()
p.add_argument("--home", required=True)
p.add_argument("--name", required=True)
p.add_argument("--text", required=True)
p.add_argument("--out", required=True)
a = p.parse_args()
os.environ["OPENMINION_HOME"] = a.home
os.makedirs(a.home, exist_ok=True)
subprocess.run([os.path.join(os.path.dirname(sys.executable), "openminion"), "config", "init"],
               check=True, capture_output=True)

from openminion import Agent  # noqa: E402

record = {"name": a.name, "pid": os.getpid(), "session_id": f"s4-{a.name}", "output": None,
          "error": None, "started": time.time()}
t0 = time.perf_counter()
try:
    with Agent(agent_id=None, name=a.name, session_id=record["session_id"]) as agent:
        record["output"] = agent.run(a.text, session_id=record["session_id"]).text
except Exception as exc:  # noqa: BLE001
    record["error"] = f"{type(exc).__name__}: {exc}"[:300]
record["elapsed_s"] = round(time.perf_counter() - t0, 2)
record["finished"] = time.time()
with open(a.out, "w") as f:
    json.dump(record, f)
