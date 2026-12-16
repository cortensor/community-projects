"""Capture demo frames from a real run against the local desk server.

Starts a run through the API, screenshots the desk every 15 seconds
while the agent works, approves the brief, and screenshots the filed
receipt and the ledger. Frames land in demo/frames/ for ffmpeg.
"""
import json
import subprocess
import time
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:8765"
FRAMES = Path(__file__).parent / "frames"
FRAMES.mkdir(exist_ok=True)
TASK = ("Payment webhook retries are duplicating orders since Tuesday. "
        "Two merchants affected, error WH-502 in the logs, about $1,400 "
        "in duplicate charges so far. Decide what to do first and who owns it.")


def call(path, body=None):
    if body is None:
        with urllib.request.urlopen(BASE + path, timeout=30) as res:
            return json.loads(res.read())
    request = urllib.request.Request(
        BASE + path, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=30) as res:
        return json.loads(res.read())


def shot(name, url):
    subprocess.run(
        ["google-chrome-stable", "--headless=new", "--disable-gpu",
         "--no-sandbox", "--hide-scrollbars", "--window-size=1440,1100",
         "--virtual-time-budget=6000", f"--screenshot={FRAMES / name}", url],
        check=False, capture_output=True, timeout=120)
    print("frame", name, flush=True)


def main():
    shot("00-desk.png", BASE + "/")
    run = call("/api/runs", {"task": TASK, "route": "ollama"})
    run_id = run["run_id"]
    print("run", run_id, flush=True)
    index = 1
    while True:
        state = call(f"/api/runs/{run_id}")
        shot(f"{index:02d}-running.png", f"{BASE}/?run={run_id}")
        index += 1
        print("status", state["status"], "events", len(state["events"]), flush=True)
        if state["status"] != "running":
            break
        time.sleep(15)
    if state["status"] == "awaiting-decision":
        shot(f"{index:02d}-pending.png", f"{BASE}/?run={run_id}")
        index += 1
        receipt = call(f"/api/runs/{run_id}/decision", {"decision": "approved"})
        print("filed", receipt["id"], receipt["proof_hash"], flush=True)
        shot(f"{index:02d}-filed.png", f"{BASE}/?receipt={receipt['id']}")
        index += 1
    shot(f"{index:02d}-ledger.png", BASE + "/#ledger-heading")
    print("frames done", index + 1)


if __name__ == "__main__":
    main()
