import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from evidence_desk import grounding
from evidence_desk.grounding import Source

ROOT = Path(__file__).resolve().parent.parent
SOURCE = grounding.read_source(str(ROOT / "fixtures" / "northwind-release.md"))
CLAIM = "Northwind Rail revenue rose 12% to $4.2 million in the third quarter"


def test_quotes_have_exact_offsets():
    quotes = grounding.extract_quotes(CLAIM, SOURCE)
    assert quotes, "expected at least one supporting quote"
    for quote in quotes:
        assert SOURCE.text[quote.start : quote.end] == quote.text
        assert quote.verify_against(SOURCE.text)


def test_top_quote_is_the_revenue_sentence():
    quotes = grounding.extract_quotes(CLAIM, SOURCE)
    assert "revenue rose 12%" in quotes[0].text


def test_figure_check_supported():
    check = grounding.check_figures(CLAIM, [SOURCE])
    assert check.consistent
    assert check.mismatched_figures == []


def test_figure_check_mismatch():
    check = grounding.check_figures(
        "Northwind Rail revenue rose 18% to $5.1 million", [SOURCE]
    )
    assert not check.consistent
    assert "18%" in check.mismatched_figures


def test_freshness_fresh_and_stale():
    reference = datetime(2026, 12, 12, 3, 0, tzinfo=timezone.utc)
    fresh = grounding.assess_freshness([SOURCE], reference_time=reference)
    assert not fresh.stale
    # The 2027 service date in the fixture is in the future and must not
    # count as the publication date.
    assert fresh.newest_source_date == "2026-12-11"
    old = Source("old.md", "old.md", "Published 1 January 2020. Revenue rose.")
    stale = grounding.assess_freshness([old], reference_time=reference)
    assert stale.stale


def test_no_date_is_stale():
    nodate = Source("x.md", "x.md", "Revenue rose a lot this quarter.")
    result = grounding.assess_freshness([nodate])
    assert result.stale
    assert result.newest_source_date is None


@contextmanager
def _serve(pages: dict[str, tuple[str, str]]):
    """Serve {path: (content_type, body)} on 127.0.0.1, ephemeral port.

    No external network: the URL-source tests fetch from this server only.
    """

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 - http.server API
            content_type, body = pages.get(
                self.path, ("text/plain", "not found")
            )
            payload = body.encode("utf-8")
            self.send_response(200 if self.path in pages else 404)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):  # keep test output clean
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        thread.join(timeout=5)


def test_url_source_html_is_fetched_and_grounded(monkeypatch):
    # A proxy env must not route the loopback fetch off-box.
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    html = (
        "<html><head><title>Release</title>"
        "<script>var tracking = 'revenue rose 99%';</script></head>"
        "<body><h1>Northwind Rail update</h1>"
        "<p>Published 11 December 2026.</p>"
        "<p>Northwind Rail revenue rose 12% to $4.2 million "
        "in the third quarter.</p></body></html>"
    )
    with _serve({"/release.html": ("text/html", html)}) as base:
        source = grounding.read_source(f"{base}/release.html")
    assert source.source_id == "release.html"
    assert source.origin.endswith("/release.html")
    assert "<" not in source.text  # tags stripped
    assert "99%" not in source.text  # script body dropped
    quotes = grounding.extract_quotes(CLAIM, source)
    assert quotes and "revenue rose 12%" in quotes[0].text
    for quote in quotes:
        assert source.text[quote.start : quote.end] == quote.text
    assert grounding.check_figures(CLAIM, [source]).consistent


def test_url_source_plain_text(monkeypatch):
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    body = (
        "Published 11 December 2026. "
        "Northwind Rail revenue rose 12% to $4.2 million "
        "in the third quarter."
    )
    with _serve({"/release.txt": ("text/plain", body)}) as base:
        source = grounding.read_source(f"{base}/release.txt")
    assert source.text == body
    assert source.source_id == "release.txt"
