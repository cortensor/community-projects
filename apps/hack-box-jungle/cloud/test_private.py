"""Who can read a private report. Start the door first (see test_door.py), with WRANGLER pointing to wrangler."""

import hashlib
import json
import os
import subprocess
import time

from helpers import NET, URL, ask, kitchen, new

ana, leo, nobody = new(), new(), new()
key = "jungle_" + "k" * 43
sha = lambda text: hashlib.sha256(text.encode()).hexdigest()
owner = lambda cookie: sha(cookie.split("=", 1)[1])
now = time.time()
rows = [
    "DELETE FROM login_tries", "DELETE FROM accounts", "DELETE FROM sessions", "DELETE FROM jobs",
    f"INSERT INTO accounts VALUES (1, 'ana', 'x.x', {now + 9e6}, 'x.x', {now + 9e6}, '{sha(key)}'), (2, 'leo', 'x.x', {now + 9e6}, 'x.x', {now + 9e6}, '')",
    f"INSERT INTO sessions VALUES ('{owner(ana)}', 1, {now}), ('{owner(leo)}', 2, {now})",
    "INSERT INTO jobs (id, owner, place, account, agent, private, name, goals, state, created, finished, report) VALUES "
    f"('private-page-1', '{owner(ana)}', 'p', 1, 0, 1, 'ana/secret', '[\"osv\"]', 'done', {now}, {now}, 'SECRET REPORT'), "
    f"('private-agent', 'agent:p', 'p', 1, 1, 1, 'ana/secret', '[\"osv\"]', 'done', {now}, {now}, 'SECRET REPORT')",
]
subprocess.run([os.environ["WRANGLER"], "d1", "execute", "hack-box-jungle", "--local", "--command", "; ".join(rows)], check=True, capture_output=True)

assert ask("/api/audits/private-page-1", cookie=ana)[0] == 200
for who in (leo, nobody, ""):
    for path in ("/api/audits/private-page-1", "/api/audits/private-page-1/report.md", "/api/audits/private-agent"):
        assert ask(path, cookie=who)[0] == 404, (who, path)
assert len(json.loads(ask("/api/mine", cookie=ana)[1])["jobs"]) == 1 and json.loads(ask("/api/mine", cookie=leo)[1])["jobs"] == []

code, body, _ = ask("/check/ana/secret?only=deps", Authorization=f"Bearer {key}")
assert code == 200 and "SECRET REPORT" in body
for headers in ({}, {"cookie": leo}):  # without the key it is a new question about a public project
    code, body, _ = ask("/check/ana/secret?only=deps", ip=f"{NET}.77", **headers)
    assert "SECRET" not in body, body

for path, method in (("/api/key", "POST"), ("/api/key", "DELETE"), ("/api/me", "DELETE"), ("/api/repos", "GET")):
    assert ask(path, method, Authorization=f"Bearer {key}")[0] == 401, "a key cannot touch the account"
assert json.loads(ask("/api/mine", Authorization=f"Bearer {key}")[1])["jobs"] == []

mine = json.loads(ask("/api/key", "POST", cookie=ana)[1])["key"]
assert ask("/check/ana/secret?only=deps", Authorization=f"Bearer {key}")[0] == 401, "the old key is dead"
assert ask("/check/ana/secret?only=deps", Authorization=f"Bearer {mine}")[0] == 200
assert ask("/api/key", "DELETE", cookie=ana)[0] == 200 and ask("/check/ana/secret?only=deps", Authorization=f"Bearer {mine}")[0] == 401
assert ask("/api/me", "DELETE", cookie=ana, Origin="https://evil.example")[0] == 403
assert ask("/api/me", "DELETE", cookie=ana)[0] == 200
assert ask("/api/audits/private-page-1", cookie=ana)[0] == 404 and json.loads(ask("/api/me", cookie=ana)[1])["login"] == ""
assert json.loads(ask("/api/me", cookie=leo)[1])["login"] == "leo"
assert not kitchen("done", id="private-agent", state="done", message="", results=[], unread={}, report="x", joined=True, tired=False)[1]["kept"]
print("private reports stay private")
