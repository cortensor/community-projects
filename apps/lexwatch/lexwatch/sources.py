"""Fetch official law pages and decode them the way a browser would.

planalto.gov.br serves `Content-Type: text/html` with no charset and windows-1252
bytes. Decoding that as UTF-8 (what OpenMinion's web.fetch does, see
openminion/openminion#1247) destroys every accented character, so this module
sniffs the encoding itself: BOM, header, <meta> prescan, then a strict UTF-8
attempt with a windows-1252 fallback (the WHATWG default for legacy pages).
"""
from __future__ import annotations

import hashlib
import re
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

# planalto.gov.br resets connections for some bare product tokens; the compatible form is accepted.
USER_AGENT = "Mozilla/5.0 (compatible; lexwatch/0.1; +https://github.com/lavinialencar/lexwatch)"
_HEADER_CHARSET = re.compile(r"charset\s*=\s*[\"']?([A-Za-z0-9._:-]+)", re.I)
_META_CHARSET = re.compile(rb"<meta[^>]+charset\s*=\s*[\"']?\s*([A-Za-z0-9._:-]+)", re.I)


def sniff_charset(content_type: str, body: bytes) -> str:
    if body.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    if body.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "utf-16"
    m = _HEADER_CHARSET.search(content_type or "")
    if m:
        return m.group(1)
    m = _META_CHARSET.search(body[:1024])
    if m:
        return m.group(1).decode("ascii", "ignore")
    try:
        body.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        return "windows-1252"


def decode_body(content_type: str, body: bytes) -> str:
    charset = sniff_charset(content_type, body)
    if charset.lower() in {"iso-8859-1", "latin-1", "latin1", "us-ascii", "ascii"}:
        charset = "windows-1252"  # WHATWG maps these labels to windows-1252
    try:
        return body.decode(charset, errors="replace")
    except LookupError:
        return body.decode("windows-1252", errors="replace")


@dataclass
class Snapshot:
    url: str
    status: int
    charset: str
    html: str
    sha256: str
    fetched_at: float


def slug(url: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", url.split("://", 1)[-1].lower()).strip("_")[:120]


def fetch(url: str, cache_dir: Path | None = None, timeout: float = 60.0) -> Snapshot:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read()
        ctype = resp.headers.get("Content-Type", "")
        status = resp.status
    charset = sniff_charset(ctype, body)
    html = decode_body(ctype, body)
    snap = Snapshot(url, status, charset, html, hashlib.sha256(body).hexdigest(), time.time())
    if cache_dir is not None:
        cache_dir.mkdir(parents=True, exist_ok=True)
        (cache_dir / f"{slug(url)}.html").write_text(html, encoding="utf-8")
    return snap


def load_cached(url: str, cache_dir: Path) -> str | None:
    path = cache_dir / f"{slug(url)}.html"
    return path.read_text(encoding="utf-8") if path.exists() else None
