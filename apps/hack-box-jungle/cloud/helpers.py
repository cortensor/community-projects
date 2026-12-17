"""Talk to a door that runs on this machine."""

import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import time

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8787"
# One address may send 12 projects in an hour. Each run of the tests comes from other addresses, so it can be repeated.
NET = f"203.{int(time.time()) % 250}.113"
SIX = f"2001:db8:{int(time.time()) % 9000:x}"
KEY = re.search(r"KITCHEN_KEY=(\S+)", (Path(__file__).parent / ".dev.vars").read_text())[1]


def ask(path, method="GET", form=None, data=None, cookie="", ip=f"{NET}.1", **headers):
    body = urllib.parse.urlencode(form, doseq=True).encode() if form is not None else json.dumps(data).encode() if data is not None else None
    method = "POST" if body and method == "GET" else method
    if method != "GET" and "Origin" not in headers and data is None:
        headers["Origin"] = URL
    request = urllib.request.Request(URL + path, body, {"Cookie": cookie, "CF-Connecting-IP": ip, **headers}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=20) as reply:
            return reply.status, reply.read().decode(), reply.headers
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode(), exc.headers


def kitchen(what, key=KEY, **data):
    code, body, _ = ask(f"/api/kitchen/{what}", data=data, Authorization=f"Bearer {key}")
    return code, json.loads(body)


def new():
    _, _, headers = ask("/api/mine")
    return headers["Set-Cookie"].split(";")[0]
