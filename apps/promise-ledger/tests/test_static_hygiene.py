"""Static UI asset hygiene tests: enforce zero XSS sinks, CDNs, or AI slop tokens."""

from __future__ import annotations

import re
from pathlib import Path

_STATIC_DIR = Path(__file__).resolve().parents[1] / "src" / "promise_ledger" / "static"


def test_static_assets_free_of_unsafe_dom_cdns_and_slop() -> None:
    files = {
        name: (_STATIC_DIR / name).read_text(encoding="utf-8")
        for name in ("index.html", "styles.css", "app.js")
    }

    forbidden_js = ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(")
    for token in forbidden_js:
        assert token not in files["app.js"], f"Unsafe DOM sink {token!r} found in app.js"

    html = files["index.html"]
    assert not re.search(r"<script[^>]+src=[\"']https?://", html, re.IGNORECASE)
    assert not re.search(r"<link[^>]+href=[\"']https?://", html, re.IGNORECASE)
    assert not re.search(r"\bon[a-z]+\s*=", html, re.IGNORECASE)

    css = files["styles.css"]
    for slop_css in ("linear-gradient", "radial-gradient", "box-shadow"):
        assert slop_css not in css, f"Disallowed CSS token {slop_css!r} in styles.css"

    combined = "\n".join(files.values())
    for leak in ("AIza", "GEMINI_API_KEY", "-----BEGIN", "\u2014", "\u2013"):
        assert leak not in combined, f"Disallowed token or punctuation {leak!r} in static assets"
