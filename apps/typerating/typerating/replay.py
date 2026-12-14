"""Replay one recorded stock/shim trial with no model: the SDK gets the recorded model replies back, in order.

    python -m typerating.replay runs/qwen3-14b "qwen3-14b|stock|M4s_same_agent|1"
    python -m typerating.replay runs/qwen3-14b all      # every SDK trial, summary in runs/<label>/replay.jsonl

A local server answers each /v1/chat/completions call with the next recorded response for that tag and keeps
the requests OpenMinion sends. If the trial fails the same way as in the ride, the failure needs no model to
reproduce: the replies are fixed, so the outcome comes from the SDK. For session trials it also reports whether
the turn-1 code word reaches the last request.
"""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def recorded(run_dir: pathlib.Path, tag: str) -> list[dict]:
    arm = tag.split("|")[1]
    rows = [json.loads(line) for line in (run_dir / f"wire_{arm}.jsonl").open(encoding="utf-8")]
    return [r for r in rows if r.get("tag") == tag and r["method"] == "POST" and r["path"].endswith("/chat/completions")]


def serve(responses: list[dict], model: str) -> tuple[ThreadingHTTPServer, list[dict]]:
    queue, seen, lock = list(responses), [], threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, status: int, payload: object) -> None:
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self._send(200, {"object": "list", "data": [{"id": model, "object": "model"}]})

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("content-length") or 0))
            with lock:
                seen.append(json.loads(body or b"{}"))
                nxt = queue.pop(0) if queue else None
            if nxt is None:
                self._send(500, {"error": {"message": "replay exhausted: the SDK asked for more than the ride did"}})
            else:
                self._send(nxt["status"], nxt["response"])

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, seen


def replay_all(run_dir: pathlib.Path) -> int:
    import subprocess
    tags = [json.loads(line)["tag"] for line in (run_dir / "results.jsonl").open(encoding="utf-8")]
    tags = [t for t in tags if t.split("|")[1] in ("stock", "shim")]
    out, same = run_dir / "replay.jsonl", 0
    with out.open("w", encoding="utf-8") as fh:
        for tag in tags:
            p = subprocess.run([sys.executable, "-m", "typerating.replay", str(run_dir), tag],
                               capture_output=True, text=True, timeout=600)
            lines = {k: v for k, _, v in (line.partition(" ") for line in p.stdout.splitlines()) if k in ("replay", "model")}
            rec = {"tag": tag, "same_outcome": p.returncode == 0, "replay": lines.get("replay", "").strip(),
                   "replies": lines.get("model", "").strip()}
            same += rec["same_outcome"]
            fh.write(json.dumps(rec) + "\n")
            print(f"{tag}: {'same' if rec['same_outcome'] else 'DIFFERENT'}", flush=True)
    print(f"{same} of {len(tags)} SDK trials replayed to the same outcome with no model ({out})")
    return 0 if same == len(tags) else 1


def main() -> int:
    run_dir, tag = pathlib.Path(sys.argv[1]), sys.argv[2]
    if tag == "all":
        return replay_all(run_dir)
    label, arm, manoeuvre, idx = tag.split("|")
    if arm not in ("stock", "shim"):
        sys.exit("replay covers SDK arms only (stock, shim)")
    recs = recorded(run_dir, tag)
    model = json.loads((run_dir / "card.json").read_text(encoding="utf-8"))["model"]
    ride = next(json.loads(line) for line in (run_dir / "results.jsonl").open(encoding="utf-8")
                if json.loads(line)["tag"] == tag)
    server, seen = serve(recs, model)
    home = pathlib.Path(tempfile.mkdtemp(prefix="typerating-replay-"))
    from .ride import configure_home
    configure_home(home, f"http://127.0.0.1:{server.server_port}/v1", model)
    os.environ["OPENMINION_HOME"] = str(home)
    os.environ.setdefault("OPENAI_COMPATIBLE_API_KEY", "local-not-secret")
    from . import manoeuvres as mv
    try:
        res = mv.run_sdk(manoeuvre, int(idx), timeout=120)
    finally:
        server.shutdown()
        shutil.rmtree(home, ignore_errors=True)
    same = bool(res["passed"]) == bool(ride["passed"]) and (res["reason"] or "")[:60] == (ride["reason"] or "")[:60]
    print(f"tag            {tag}")
    print(f"ride           passed={ride['passed']} reason={(ride['reason'] or '')[:100]}")
    print(f"replay         passed={res['passed']} reason={(res['reason'] or '')[:100]}")
    print(f"model replies  {len(seen)} asked, {len(recs)} recorded")
    if manoeuvre.startswith("M4"):
        word = mv._variant(int(idx))["word"]
        turn2 = [json.dumps(r.get("messages", []), ensure_ascii=False) for r in seen
                 if "What is my deployment code word?" in json.dumps(r.get("messages", []), ensure_ascii=False)]
        hit = sum(1 for t in turn2 if word in t)
        print(f"turn-1 word    '{word}' in {hit} of {len(turn2)} turn-2 requests")
    print("same outcome   " + ("yes" if same else "no"))
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main())
