"""Deterministic, read-only website checks used as OpenMinion tools.

Every function returns plain facts (status codes, tags found) so the model
judges evidence instead of guessing. Network calls have short timeouts.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from html.parser import HTMLParser
from urllib.parse import urlparse

UA = "Mozilla/5.0 (GoLiveGate; +https://github.com/DesignMaster-Solutions/golive-gate)"
AI_BOTS = [
    "GPTBot", "OAI-SearchBot", "ChatGPT-User", "PerplexityBot",
    "ClaudeBot", "Claude-User", "Google-Extended", "Applebot-Extended",
]


def fetch(url: str, limit: int = 600_000) -> tuple[int, str, str]:
    """Return (status, final_url, body). Status 0 means the request failed."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})  # a bad URL (e.g. "Sitemap: x") is status 0
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, r.geturl(), r.read(limit).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        try:
            return e.code, e.geturl() or url, e.read(limit).decode("utf-8", "replace")
        finally:
            e.close()
    except Exception as e:  # DNS, TLS, timeout
        return 0, url, f"{type(e).__name__}: {e}"


def origin(url: str) -> str:
    p = urlparse(url if "://" in url else f"https://{url}")
    return f"{p.scheme}://{p.netloc}"


class _Head(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.meta: dict[str, str] = {}
        self.links: dict[str, str] = {}
        self.title = ""
        self.h1: list[str] = []
        self.ld: list[str] = []
        self._in: str | None = None
        self._svg = 0  # <title> inside inline SVG icons is not the page title

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "svg":
            self._svg += 1
        if tag == "meta":
            key = a.get("name") or a.get("property")
            if key:
                self.meta[key.lower()] = a.get("content", "")
        elif tag == "link" and a.get("rel"):
            for rel in a["rel"].lower().split():
                self.links.setdefault(rel, a.get("href", ""))
        elif tag == "html" and a.get("lang"):
            self.meta["html:lang"] = a["lang"]
        elif tag == "title" and (self._svg or self.title):
            return
        elif tag in ("title", "h1") or (tag == "script" and a.get("type") == "application/ld+json"):
            self._in = "ld" if tag == "script" else tag
            if tag == "h1":
                self.h1.append("")
            if tag == "script":
                self.ld.append("")

    def handle_endtag(self, tag):
        if tag == "svg" and self._svg:
            self._svg -= 1
        if tag in ("title", "h1", "script"):
            self._in = None

    def handle_data(self, data):
        if self._in == "title":
            self.title += data
        elif self._in == "h1":
            self.h1[-1] += data
        elif self._in == "ld":
            self.ld[-1] += data


def _ld_types(blocks: list[str]) -> list[str]:
    types: list[str] = []

    def walk(node):
        if isinstance(node, dict):
            t = node.get("@type")
            types.extend(t if isinstance(t, list) else [t] if t else [])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    for b in blocks:
        try:
            walk(json.loads(b))
        except ValueError:
            types.append("INVALID_JSON_LD")
    return sorted(set(map(str, types)))


def page_facts(url: str) -> dict:
    """Head tags of one page: title, description, canonical, Open Graph, JSON-LD types, h1."""
    status, final, body = fetch(url)
    p = _Head()
    if status:
        p.feed(body)
    m = p.meta
    return {
        "url": url, "status": status, "final_url": final,
        "title": p.title.strip(), "title_len": len(p.title.strip()),
        "description": m.get("description", ""), "description_len": len(m.get("description", "")),
        "canonical": p.links.get("canonical", ""),
        "og": {k: m.get(k, "") for k in ("og:title", "og:description", "og:image", "og:url")},
        "lang": m.get("html:lang", ""), "viewport": bool(m.get("viewport")),
        "favicon": bool(p.links.get("icon") or p.links.get("shortcut")),
        "apple_touch_icon": bool(p.links.get("apple-touch-icon")),
        "h1": [h.strip() for h in p.h1][:3],
        "json_ld_types": _ld_types(p.ld),
        "error": body if status == 0 else "",
    }


def robots_facts(site: str) -> dict:
    """robots.txt: whether it exists, sitemap lines, and which AI crawlers are fully blocked."""
    status, _, body = fetch(origin(site) + "/robots.txt")
    if status != 200:
        return {"status": status, "exists": False, "sitemaps": [], "ai_bots_blocked": []}
    groups = _robots_groups(body)

    def blocked(bot: str) -> bool:
        # RFC 9309: a named group replaces "*" entirely; a bot is blocked when an ordinary page is disallowed.
        return not _robots_allows(groups.get(bot.lower(), groups.get("*", [])), "/golive-gate-page")
    return {
        "status": status, "exists": True,
        "sitemaps": re.findall(r"(?im)^\s*sitemap:\s*(\S+)", body),
        "ai_bots_blocked": [b for b in AI_BOTS if blocked(b)],
        "wildcard_blocks_all": blocked("*"),
    }


def _robots_groups(body: str) -> dict[str, list[tuple[bool, str]]]:
    """user-agent (lowercase) -> [(allow, path pattern)]; repeated groups for one agent are merged."""
    groups: dict[str, list[tuple[bool, str]]] = {}
    agents: list[str] = []
    last_was_agent = False
    for raw in body.splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        k, v = (s.strip() for s in line.split(":", 1))
        k = k.lower()
        if k == "user-agent":
            agents = agents + [v.lower()] if last_was_agent else [v.lower()]
            for a in agents:
                groups.setdefault(a, [])
            last_was_agent = True
            continue
        last_was_agent = False
        if k in ("allow", "disallow") and v:  # an empty Disallow allows everything
            for a in agents:
                groups[a].append((k == "allow", v))
    return groups


def _robots_allows(rules: list[tuple[bool, str]], path: str) -> bool:
    """Longest matching pattern wins, Allow wins a tie; `*` is any run and a trailing `$` anchors the end."""
    best: tuple[int, bool] = (-1, True)
    for allow, pat in rules:
        rx = re.escape(pat.rstrip("$")).replace(r"\*", ".*") + ("$" if pat.endswith("$") else "")
        if re.match(rx, path):
            best = max(best, (len(pat), allow))
    return best[1]


def sitemap_facts(site: str, declared: list[str] | None = None, limit: int = 600_000) -> dict:
    """First sitemap (declared in robots.txt or /sitemap.xml): status, URL count and whether we cut it short."""
    url = (declared or [origin(site) + "/sitemap.xml"])[0]
    status, _, body = fetch(url, limit + 1)
    xml = _COMMENT.sub("", body)
    return {"url": url, "status": status,
            "url_count": len(re.findall(r"<(?:[\w.-]+:)?loc[\s>]", xml)) if status == 200 else 0,
            "is_index": bool(re.search(r"<(?:[\w.-]+:)?sitemapindex[\s>]", xml)),
            "truncated": len(body.encode()) > limit}


def llms_facts(site: str) -> dict:
    """/llms.txt and /llms-full.txt: present as text and not an HTML fallback page."""
    out = {}
    for path in ("/llms.txt", "/llms-full.txt"):
        status, _, body = fetch(origin(site) + path, 200_000)
        is_html = re.sub(r"^\s*(?:<!--.*?-->\s*)*", "", body, flags=re.S).lower().startswith(("<!doctype", "<html"))
        out[path] = {"status": status, "ok": status == 200 and not is_html and len(body.strip()) > 50,
                     "bytes": len(body), "first_line": body.strip().splitlines()[0][:120] if body.strip() else ""}
    return out


_COMMENT = re.compile(r"<!--.*?-->", re.S)

# The checks the judge must return, each exactly once; the first four fail into "blocked".
REPORT_CHECKS = ["title", "canonical", "sitemap", "real_404", "description", "og", "json_ld", "lang", "icons",
                 "robots_ai", "llms_txt"]
BLOCKING = set(REPORT_CHECKS[:4])


def report_problems(verdict: str, rows: list[dict], home_status: int) -> list[str]:
    """Why a judged report cannot be published as is (empty list = consistent with the facts and the rules)."""
    names = [r["name"] for r in rows]
    problems = [f"missing: {n}" for n in REPORT_CHECKS if n not in names]
    problems += [f"duplicate: {n}" for n in sorted({n for n in names if names.count(n) > 1})]
    problems += [f"unknown: {n}" for n in sorted(set(names) - set(REPORT_CHECKS))]
    status = {r["name"]: r["status"] for r in rows}
    if home_status != 200 or any(status.get(n) == "fail" for n in BLOCKING):
        expected = "blocked"
    elif any(v != "pass" for v in status.values()):
        expected = "ready_with_warnings"
    else:
        expected = "ready"
    if verdict != expected:
        problems.append(f"verdict {verdict} but the checks and home status {home_status} give {expected}")
    return problems


def fact_problems(rows: list[dict], facts: dict) -> list[str]:
    """Reject check statuses contradicted by collected facts, before publishing.

    Blocking requirements must fail when unmet. Other unmet requirements may be
    warn or fail, except invalid JSON-LD must fail; none may pass. A successful observation must pass. Explanatory
    prose stays model-generated and is not verified by this deterministic guard.
    """
    home = facts.get("home", {})
    crawlers = facts.get("crawlers", {})
    robots = crawlers.get("robots", {})
    sitemap = crawlers.get("sitemap", {})
    ld = home.get("json_ld_types", [])
    observed = {
        "title": 10 <= len(home.get("title", "").strip()) <= 65,
        "canonical": bool(home.get("canonical", "").strip()),
        "sitemap": sitemap.get("status") == 200 and sitemap.get("url_count", 0) > 0,
        "real_404": facts.get("404", {}).get("status") == 404,
        "description": 50 <= len(home.get("description", "").strip()) <= 160,
        "og": all(home.get("og", {}).get(key, "").strip()
                  for key in ("og:title", "og:description", "og:image")),
        "json_ld": bool(ld) and "INVALID_JSON_LD" not in ld,
        "lang": bool(home.get("lang", "").strip()),
        "icons": bool(home.get("favicon") and home.get("apple_touch_icon")),
        "robots_ai": robots.get("status") == 200 and robots.get("exists") is True
                     and robots.get("ai_bots_blocked") == [],
        "llms_txt": crawlers.get("llms", {}).get("/llms.txt", {}).get("ok") is True,
    }
    problems = []
    for row in rows:
        name, status = row["name"], row["status"]
        if name not in observed:  # report_problems handles unknown/missing/duplicate rows
            continue
        must_fail = name in BLOCKING or (name == "json_ld" and "INVALID_JSON_LD" in ld)
        allowed = {"pass"} if observed[name] else {"fail"} if must_fail else {"warn", "fail"}
        if status not in allowed:
            problems.append(f"{name}: {status} contradicts tool facts (expected {'/'.join(sorted(allowed))})")
    return problems


def not_found_facts(site: str) -> dict:
    """A random missing path must answer HTTP 404 (soft-404 pages hurt indexing)."""
    status, final, _ = fetch(origin(site) + "/golive-gate-missing-page-7f3a")
    return {"status": status, "final_url": final, "real_404": status == 404}
