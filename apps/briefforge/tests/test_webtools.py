"""Tests for BriefForge's keyless web helpers (offline-safe).

Live HTTP is only used against a local test server fixture; the public
search APIs are tested through canned payloads via monkeypatching.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from briefforge import webtools


class _FixtureHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):  # noqa: N802 - stdlib name
        if self.path == "/page":
            body = (
                "<html><head><title>Test Page</title></head><body>"
                "<h1>Hello</h1><p>Visible text here.</p>"
                "<script>var secret = 1;</script></body></html>"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()


@pytest.fixture(scope="module")
def local_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FixtureHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def test_fetch_url_rejects_http(local_server):
    result = webtools.fetch_url_text(local_server + "/page")
    assert result["error"] == "only https URLs are fetched"


def test_fetch_url_text_extraction(monkeypatch):
    html = (
        "<html><head><title>My Title</title></head><body>"
        "<p>First para.</p><script>hidden();</script><p>Second para.</p>"
        "</body></html>"
    )

    class FakeResp:
        status = 200
        headers = {"Content-Type": "text/html; charset=utf-8"}

        def read(self, *a):
            return html.encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(
        webtools.urllib.request, "urlopen", lambda req, timeout=None: FakeResp()
    )
    result = webtools.fetch_url_text("https://example.com/x")
    assert result["title"] == "My Title"
    assert "First para." in result["text"]
    assert "Second para." in result["text"]
    assert "hidden" not in result["text"]


def test_wikipedia_search_parses_opensearch(monkeypatch):
    payload = ["q", ["Alpha", "Beta"], ["", ""], ["https://en.wikipedia.org/wiki/Alpha", "https://en.wikipedia.org/wiki/Beta"]]
    monkeypatch.setattr(webtools, "_http_get_json", lambda url: payload)
    results = webtools._wikipedia_search("q", 2)
    assert [r["title"] for r in results] == ["Alpha", "Beta"]
    assert results[0]["source"] == "wikipedia"


def test_search_public_dedupes_and_caps(monkeypatch):
    def fake_json(url):
        if "wikipedia" in url:
            return ["q", ["A"], [""], ["https://example.com/a"]]
        if "hn.algolia" in url:
            return {"hits": [{"title": "A", "url": "https://example.com/a", "objectID": "1"}]}
        if "api.github.com" in url:
            return {"items": [{"full_name": "x/y", "html_url": "https://example.com/b", "description": "d"}]}
        if "openalex" in url:
            return {"results": [{"title": "Paper", "doi": "https://doi.org/10.1/abc"}]}
        return None

    monkeypatch.setattr(webtools, "_http_get_json", fake_json)
    results = webtools.search_public("q", limit=3)
    urls = [r["url"] for r in results]
    assert len(urls) == len(set(urls))  # deduped
    assert len(results) == 3


def test_search_public_survives_dead_sources(monkeypatch):
    monkeypatch.setattr(webtools, "_http_get_json", lambda url: None)
    assert webtools.search_public("q") == []
