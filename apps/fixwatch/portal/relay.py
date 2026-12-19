"""Local relay between OpenMinion and the Cortensor Portal. It does three things:

1. Sends a refused call again. The Portal answers HTTP 502 when a router fails, and OpenMinion 0.1.27 never sends a
   Portal call again, so one 502 can end a turn. A chat completion changes nothing, so a second one only costs tokens.
2. Asks for the SDK's typed answers as plain JSON. OpenMinion forces a `submit_output` tool call while its prompt says
   "Return JSON only". The model then writes the JSON as text, and the Portal turns that good answer into a 502 ("Model
   response did not contain the required tool call"). OpenMinion reads a plain JSON reply just as well.
3. Logs every reply.

    python portal/relay.py portal/runs/calls.jsonl      # then point the provider's base_url at http://127.0.0.1:8897/v1

The log holds the Portal's status, response id, model, token counts and reply for each try. No key and no prompt.
"""
import json
import sys
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORTAL = "https://api.cortensor.app"
TRIES, WAIT_S, TIMEOUT_S = 6, 15, 300
AGAIN = (502, 503, 504)


def send(path: str, body: bytes, auth: str) -> tuple[int, bytes]:
    req = urllib.request.Request(PORTAL + path, body, {"Authorization": auth, "Content-Type": "application/json", "User-Agent": "fixwatch"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except OSError as e:
        return 504, json.dumps({"error": {"message": f"no reply from the Portal: {type(e).__name__}", "type": "relay"}}).encode()


def as_plain_json(ask: dict) -> dict:
    """A request that forces one tool call, rewritten to ask for the same object as text. Others are returned as they are."""
    if not isinstance(ask.get("tool_choice"), dict):
        return ask
    schema = ask["tools"][0]["function"]["parameters"]
    messages = [m for m in ask["messages"] if not str(m.get("content")).startswith("Tool-calling contract:")]
    last = messages[-1] | {"content": f"{messages[-1]['content']}\n\nReply with one JSON object and nothing else. It must fit this JSON schema:\n{json.dumps(schema)}"}
    return {k: v for k, v in ask.items() if k not in ("tools", "tool_choice")} | {"messages": messages[:-1] + [last]}


def only_json(text: str) -> str:
    """The first JSON object in the reply, or "" when there is none."""
    start = text.find("{")
    try:
        return text[start:start + json.JSONDecoder().raw_decode(text[start:])[1]] if start >= 0 else ""
    except ValueError:
        return ""


def forward(path: str, body: bytes, auth: str, log, post=send, wait=time.sleep) -> tuple[int, bytes]:
    """The first answer that is not a 502, 503 or 504, or the last of TRIES."""
    ask = json.loads(body)
    tools = [t["function"]["name"] for t in ask.get("tools") or []]
    plain = as_plain_json(ask)
    body = body if plain is ask else json.dumps(plain).encode()
    for attempt in range(1, TRIES + 1):
        t0 = time.time()
        code, out = post(path, body, auth)
        try:
            d = json.loads(out)
        except ValueError:
            d = {"error": {"message": out.decode("utf-8", "replace")[:300]}}
        rec = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "model": ask.get("model"), "tools": tools, "try": attempt,
               "http": code, "asked_as": "tools" if plain is ask else "plain JSON", "seconds": round(time.time() - t0, 1)}
        if code == 200:
            msg = d["choices"][0]["message"]
            rec |= {"id": d.get("id"), "served_model": d.get("model"), "usage": d.get("usage"), "reply": msg.get("content"), "tool_calls": msg.get("tool_calls")}
            if plain is not ask:
                msg["content"] = only_json(msg.get("content") or "")
                code, out = (200, json.dumps(d).encode()) if msg["content"] else (502, out)
        if code != 200:
            rec["error"] = d.get("error") or {"message": "no JSON object in the reply"}
        log(rec)
        if code not in AGAIN or attempt == TRIES:
            return code, out
        wait(WAIT_S)


def main() -> None:
    path = sys.argv[1]

    def log(rec: dict) -> None:
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(rec) + "\n")
        print(rec["at"], rec["model"], rec["http"], f"{rec['seconds']} s", f"try {rec['try']}", (rec.get("error") or {}).get("message", ""), flush=True)

    class Relay(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            code, out = forward(self.path, body, self.headers["Authorization"], log)
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[2]) if len(sys.argv) > 2 else 8897), Relay).serve_forever()


if __name__ == "__main__":
    main()
