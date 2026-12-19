"""Look at a running app from the outside. Standard library only.

It shares the network of the app's container, so 127.0.0.1 is all it can reach.
Prints one JSON object: {"pages": n, "findings": [...], "load": {...}}
"""

import json
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:8000"
MAX_PAGES = 25
WALK_SECONDS = 150  # launch.py stops the whole probe at 240
MARK = "jx7<q>"
LEAK = re.compile(r"Traceback \(most recent call last\)|Werkzeug Debugger|DEBUG = True|sqlite3\.\w+Error|psycopg2?\.|SQL syntax")
PRIVATE = {
    "/.env": re.compile(r"^\s*[A-Z][A-Z0-9_]+\s*=", re.M),
    "/.git/config": re.compile(r"\[core\]"),
    "/config.json": re.compile(r"(?i)(password|secret|token|api_?key)"),
    "/backup.sql": re.compile(r"(?i)(create table|insert into)"),
}
HEADERS = {
    "Content-Security-Policy": "The browser gets no rule about which scripts may run.",
    "X-Content-Type-Options": "The browser may guess the type of a file and run it.",
}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def ask(path, headers=None, timeout=8):
    request = urllib.request.Request(BASE + path, headers={"User-Agent": "jungle-probe", **(headers or {})})
    try:
        with OPENER.open(request, timeout=timeout) as reply:
            return reply.status, dict(reply.headers), reply.read(200_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read(200_000).decode("utf-8", "replace")
    except OSError as exc:
        return 0, {}, type(exc).__name__


def clip(text, around=0, size=700):
    start = max(0, around - 250)
    return text[start : start + size]


def main(hints):
    findings, seen, todo = [], {}, ["/", *hints]

    def add(rule, title, severity, path, status, headers, body):
        if any(f["rule"] == rule and f["path"].split("?")[0] == path.split("?")[0] for f in findings):
            return
        shown = "\n".join(f"{k}: {v}" for k, v in list(headers.items())[:12])
        findings.append({
            "rule": rule, "title": title, "severity": severity, "path": path,
            "evidence": f"GET {path}\nHTTP {status}\n{shown}\n\n{body}",
        })

    status, _, body = ask("/openapi.json")
    params = {}
    if status == 200:
        try:
            for path, methods in json.loads(body).get("paths", {}).items():
                if "get" in methods and "{" not in path:
                    todo.append(path)
                    params[path] = [p["name"] for p in methods["get"].get("parameters", []) if p.get("in") == "query"]
        except (ValueError, AttributeError, KeyError, TypeError):
            pass

    # The whole visit has a limit outside (launch.py). A slow app must still get the part we saw,
    # so the walk stops by itself with time to spare for the last checks.
    end = time.monotonic() + WALK_SECONDS
    while todo and len(seen) < MAX_PAGES and time.monotonic() < end:
        raw = todo.pop(0)
        path, _, query = raw.partition("?")
        if path in seen or not path.startswith("/") or path.startswith("//"):
            continue
        status, headers, body = ask(path)
        seen[path] = status
        if status == 0:
            add("no-answer", "This page never answers", "medium", path, status, headers, body)
            continue
        found = LEAK.search(body)
        if found:
            add("error-leak", "An error page shows the inside of the app", "high", path, status, headers, clip(body, found.start()))
        elif status >= 500:
            add("crash", "This page crashes when opened plainly", "medium", path, status, headers, clip(body))
        for link in re.findall(r"""(?:href|action)=["'](/[^"'#]*)""", body):
            todo.append(link)
            names = [k for k, _ in urllib.parse.parse_qsl(link.partition("?")[2], keep_blank_values=True)]
            params.setdefault(link.partition("?")[0], []).extend(names)
        names = set(params.get(path, [])) | {k for k, _ in urllib.parse.parse_qsl(query, keep_blank_values=True)}
        names |= set(re.findall(r"""<input[^>]+name=["']([\w-]+)""", body))
        for name in sorted(names)[:6]:
            if time.monotonic() > end:
                break
            for value, kind in ((MARK, "mark"), ("'", "quote")):
                tried = f"{path}?{urllib.parse.urlencode({name: value})}"
                code, head, text = ask(tried)
                leak = LEAK.search(text)
                if kind == "mark" and MARK in text and "html" in head.get("Content-Type", head.get("content-type", "")):
                    add("reflected-html", f"'{name}' is put in the page without cleaning it", "high", tried, code, head, clip(text, text.find(MARK)))
                if leak:
                    add("error-leak", "An error page shows the inside of the app", "high", tried, code, head, clip(text, leak.start()))
                elif code >= 500:
                    add("crash", f"An odd value in '{name}' crashes the page", "medium", tried, code, head, clip(text))

    for path, sign in PRIVATE.items():
        status, headers, body = ask(path)
        if status == 200 and sign.search(body):
            add("private-file", "Anyone can download a private file", "critical", path, status, headers, "(content hidden)")

    status, headers, body = ask("/", {"Origin": "https://stranger.example"})
    low = {k.lower(): v for k, v in headers.items()}
    if low.get("access-control-allow-origin") == "https://stranger.example" and low.get("access-control-allow-credentials") == "true":
        add("open-cors", "Any website can read pages with the visitor's session", "high", "/", status, headers, "")
    if "html" in low.get("content-type", ""):
        for name, why in HEADERS.items():
            if name.lower() not in low:
                add(f"no-{name.lower()}", f"Missing protection: {name}. {why}", "low", "/", status, headers, "")

    print(json.dumps({"pages": len(seen), "findings": findings, "load": load()}))


def load(total=150, hands=10):
    """A short burst against our own copy: enough to see if it stands."""

    times, failed, lock = [], [0], threading.Lock()
    left = list(range(total))
    end = time.monotonic() + 20

    def hit():
        while time.monotonic() < end:
            with lock:
                if not left:
                    return
                left.pop()
            started = time.monotonic()
            status, _, _ = ask("/", timeout=5)
            with lock:
                times.append(time.monotonic() - started)
                failed[0] += status == 0 or status >= 500

    workers = [threading.Thread(target=hit) for _ in range(hands)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    times.sort()
    return {"requests": len(times), "failed": failed[0], "p95_ms": round(times[int(len(times) * 0.95)] * 1000) if times else None}


if __name__ == "__main__":
    main(json.loads(sys.argv[1]) if len(sys.argv) > 1 else [])
