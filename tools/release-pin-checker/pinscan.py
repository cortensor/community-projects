"""Deterministic helpers for the Release Pin Checker agent.

The agent (agent.py) decides what to look at and writes the report; these functions do the exact work:
GitHub release digests, the consumer repo's build files, and where each download is or is not checksum-checked.
"""
from __future__ import annotations

import json
import os
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass

API = "https://api.github.com"
BUILD_FILE = re.compile(r"(^|/)(Dockerfile[^/]*|Makefile|[^/]*\.mk|[^/]*\.sh|[^/]*\.ya?ml)$")
HEX64 = re.compile(r"\b[0-9a-f]{64}\b")
CHECK = re.compile(r"sha256sum\s+-c|shasum\s+-a\s*256\s+-c|sha256\s+-c|--checksum|\bsha256:\s*[0-9a-f]{64}|!=\s*\"?\$+\{?expected")
ASSIGN = re.compile(r"^\s*(?:export\s+|ENV\s+|ARG\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*(?::=|\?=|=)\s*(.*)$")
FETCH = re.compile(r"\b(curl|wget)\b")


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "release-pin-agent", "Accept": "application/vnd.github+json"})
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def release_assets(repo: str, tag: str) -> dict:
    data = json.loads(_get(f"{API}/repos/{repo}/releases/tags/{tag}"))
    return {
        "repo": repo,
        "tag": tag,
        "immutable": data.get("immutable"),
        "author": (data.get("author") or {}).get("login"),
        "assets": [
            {
                "name": a["name"],
                "size": a["size"],
                "sha256": (a.get("digest") or "").removeprefix("sha256:") or None,
                "uploader": (a.get("uploader") or {}).get("login"),
                "url": a["browser_download_url"],
            }
            for a in data.get("assets", [])
        ],
    }


def build_files(repo: str, ref: str, limit: int = 200) -> list[str]:
    tree = json.loads(_get(f"{API}/repos/{repo}/git/trees/{ref}?recursive=1"))
    paths = [t["path"] for t in tree.get("tree", []) if t.get("type") == "blob" and BUILD_FILE.search(t["path"])]
    paths = [p for p in paths if not re.search(r"(^|/)(node_modules|vendor|third_party|testdata)/", p)]
    # Build scripts first, CI YAML last: the downloads that end up in binaries live in Dockerfiles, Makefiles and scripts.
    paths.sort(key=lambda p: (p.endswith((".yml", ".yaml")), p.count("/"), p))
    return paths[:limit]


def raw_file(repo: str, ref: str, path: str, max_bytes: int = 200_000) -> str:
    return _get(f"https://raw.githubusercontent.com/{repo}/{ref}/{path}")[:max_bytes].decode("utf-8", "replace")


@dataclass
class Site:
    path: str
    line: int
    text: str
    checked: bool
    evidence: str


def download_sites(path: str, text: str, needles: list[str], window: int = 3) -> list[Site]:
    """Lines that fetch something matching one of the needles, and whether a checksum check follows."""
    lines = text.splitlines()
    out: list[Site] = []
    for i, line in enumerate(lines):
        if not FETCH.search(line) or not any(n in line for n in needles):
            continue
        tail = lines[i : i + window + 1]
        hit = next((t for t in tail if CHECK.search(t)), "")
        out.append(Site(path, i + 1, line.strip()[:200], bool(hit), hit.strip()[:160]))
    return out


def pins_in(text: str) -> set[str]:
    return set(HEX64.findall(text))


def scan(producer: str, tag: str, consumer: str, ref: str) -> dict:
    """End-to-end check used by the agent's main tool."""
    rel = release_assets(producer, tag)
    base = f"{producer}/releases/download/{tag}"
    files = build_files(consumer, ref)
    texts: dict[str, str] = {}

    def fetch(p: str) -> tuple[str, str | None]:
        try:
            return p, raw_file(consumer, ref, p)
        except Exception:
            return p, None

    with ThreadPoolExecutor(max_workers=12) as pool:
        for p, text in pool.map(fetch, files):
            if text is not None:
                texts[p] = text
    # Variables that hold a release URL, directly or through another variable or a `print NAME` helper.
    names: set[str] = set()
    for _ in range(3):
        for text in texts.values():
            for line in text.splitlines():
                m = ASSIGN.match(line)
                if m and (base in m.group(2) or any(n in m.group(2) for n in names)):
                    names.add(m.group(1))
    needles = [base] + sorted(names)
    sites: list[Site] = []
    pins: dict[str, list[str]] = {}
    related: list[str] = []
    for p, text in texts.items():
        if not any(n in text for n in needles):
            continue
        related.append(text)
        sites += download_sites(p, text, needles)
        for h in pins_in(text):
            pins.setdefault(h, []).append(p)
    assets = []
    for a in rel["assets"]:
        pinned_in = pins.get(a["sha256"] or "", [])
        # Only assets whose release URL appears in the consumer need a pin (not a .so it never fetches).
        used = any(f"{base}/{a['name']}" in t for t in related)
        assets.append({**a, "used": used, "pinned_in": pinned_in, "pin_matches_release": bool(pinned_in)})
    return {
        "release": {k: rel[k] for k in ("repo", "tag", "immutable", "author")},
        "assets": assets,
        "files_scanned": len(texts),
        "url_variables": sorted(names),
        "download_sites": [asdict(s) for s in sites],
        "unchecked_sites": [asdict(s) for s in sites if not s.checked],
    }
