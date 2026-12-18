"""Demo vulnerable target (stdlib only, no dependencies).

Two endpoints:
  GET /search?q=<term>  — reflects q unescaped (reflected XSS, real bug).
  GET /user?id=<id>     — returns one user by id; unknown id -> 404.
                          (No SQL injection: id is matched exactly.)

Run:  python vuln_app.py [port]   (default 18099)
"""
import html
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

USERS = {"1": "alice", "2": "bob", "3": "carol"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, body: str, code: int = 200):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)
        if parsed.path == "/search":
            q = qs.get("q", [""])[0]
            # BUG (intentional): q is reflected without escaping.
            self._send(f"<html><body>Results for: {q}</body></html>")
        elif parsed.path == "/user":
            user_id = qs.get("id", [""])[0]
            if user_id in USERS:
                self._send(json.dumps({"id": user_id, "name": USERS[user_id]}))
            else:
                self._send("user not found", 404)
        else:
            self._send("not found", 404)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 18099
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
