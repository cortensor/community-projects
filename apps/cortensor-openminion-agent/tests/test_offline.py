"""Offline unit tests for brief_agent (no network, no API key).

openminion/pydantic are stubbed when not installed so the pure logic
(citation integrity, SSRF guard, Bing parsing, brief parsing) can be
tested anywhere:  python3 -m unittest discover -s tests -v
These tests do NOT exercise the live SDK or a model run.
"""

from __future__ import annotations

import json
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    import openminion  # noqa: F401
except ModuleNotFoundError:
    stub = types.ModuleType("openminion")

    def _tool(*_args, **_kwargs):
        return lambda fn: fn

    stub.tool = _tool
    stub.Agent = object
    stub.AgentOutputValidationError = type(
        "AgentOutputValidationError", (Exception,), {}
    )
    stub.ProviderError = type("ProviderError", (Exception,), {})
    sys.modules["openminion"] = stub

try:
    import pydantic  # noqa: F401
except ModuleNotFoundError:
    stub = types.ModuleType("pydantic")

    class BaseModel:
        def __init__(self, **kwargs):
            for key, value in kwargs.items():
                setattr(self, key, value)

        def model_dump_json(self, indent=None):
            return json.dumps(self.__dict__, indent=indent)

    stub.BaseModel = BaseModel
    stub.Field = lambda *a, **k: None
    sys.modules["pydantic"] = stub

from brief_agent import tools  # noqa: E402
from brief_agent.agent import (  # noqa: E402
    Brief,
    _brief_from_raw_text,
    _clean_prose,
    _citation_urls,
    _model_label_from_config,
    _render_markdown,
    _sanitize_brief,
    _verified_citations,
    slugify,
)


class CitationIntegrityTests(unittest.TestCase):
    def test_only_recorded_urls_survive_deduped_and_capped(self):
        recorded = [f"https://example.com/{i}" for i in range(8)]
        recorded.insert(2, recorded[0])  # duplicate
        result = _verified_citations(recorded)
        self.assertEqual(result, [f"https://example.com/{i}" for i in range(6)])

    def test_no_recorded_urls_means_no_citations(self):
        # A model-invented source must never appear: run_brief passes
        # only recorded_urls() here, so empty in = empty out.
        self.assertEqual(_verified_citations([]), [])

    def test_clear_recorded_urls_prevents_cross_run_leak(self):
        tools.clear_recorded_urls()
        tools._record_url("https://example.com/old-topic")
        self.assertEqual(tools.recorded_urls(), ["https://example.com/old-topic"])
        tools.clear_recorded_urls()
        self.assertEqual(tools.recorded_urls(), [])


class PublicUrlGuardTests(unittest.TestCase):
    def test_public_urls_allowed(self):
        for url in (
            "https://solana.com/learn",
            "http://en.wikipedia.org/wiki/Solana",
            "https://8.8.8.8/path",
            # Numeric spellings of a public address stay allowed:
            # 134744072 is inet_aton for 8.8.8.8.
            "https://134744072/path",
            "http://[::ffff:8.8.8.8]/path",
        ):
            self.assertTrue(tools._is_public_web_url(url), url)

    def test_local_and_private_urls_refused(self):
        for url in (
            "http://localhost:8000/admin",
            "http://foo.localhost/",
            "http://printer.local/",
            "http://127.0.0.1/",
            "http://10.0.0.5/",
            "http://192.168.1.1/router",
            "http://172.16.0.9/",
            "http://169.254.169.254/latest/meta-data/",
            "http://[::1]/",
            # inet_aton spellings the resolver maps to loopback /
            # private / metadata addresses — ip_address() alone
            # rejects these, so they must not pass as hostnames.
            "http://127.1/",
            "http://2130706433/",  # 127.0.0.1 as one decimal number
            "http://0x7f000001/",  # 127.0.0.1 in hex
            "http://0177.0.0.1/",  # 127.0.0.1 in octal
            "http://0/",  # 0.0.0.0
            "http://2852039166/",  # 169.254.169.254 metadata
            "http://3232235521/",  # 192.168.0.1 as one number
            "http://192.168.257/",  # 192.168.1.1, last part 16 bits
            "http://[::ffff:127.0.0.1]/",  # IPv4-mapped loopback
            "http://[2002:7f00:1::]/",  # 6to4 embedding 127.0.0.1
            "https://user:pass@example.com/",  # credentials never fetched/cited
            "http://example.com:99999/",  # invalid port (urllib would ignore it)
            "http://example.com:abc/",
            "file:///etc/passwd",
            "ftp://example.com/",
            "not a url",
            "",
        ):
            self.assertFalse(tools._is_public_web_url(url), url)

    def test_fetch_url_refuses_localhost_without_network(self):
        result = tools.fetch_url("http://127.0.0.1:9/secret")
        self.assertIn("FETCH FAILED", result["data"])
        self.assertIn("retrieved_at", result)

    def test_fetch_url_refuses_numeric_loopback_without_network(self):
        result = tools.fetch_url("http://2130706433:9/secret")
        self.assertIn("FETCH FAILED", result["data"])
        self.assertIn("not a public web URL", result["data"])


class SearchToolTests(unittest.TestCase):
    def test_empty_query_and_bad_count_do_not_crash(self):
        self.assertIn("SEARCH FAILED", tools.search_web("  ")["data"])

    def test_parse_bing_unwraps_and_skips_bing_links(self):
        import base64

        target = "https://solana.com/learn"
        encoded = "a1" + base64.urlsafe_b64encode(target.encode()).decode()
        html = (
            '<li class="b_algo"><h2><a href="https://www.bing.com/ck/a?u='
            + encoded
            + '">Solana Learn</a></h2>'
            '<div class="b_caption"><p>Learn <b>Solana</b></p></div></li>'
            '<li class="b_algo"><h2><a href="https://www.bing.com/search?q=x">'
            "Bing itself</a></h2></li>"
        )
        results = tools._parse_bing(html)
        self.assertEqual(results, [(target, "Solana Learn", "Learn Solana")])


class BriefParsingTests(unittest.TestCase):
    def test_slugify(self):
        self.assertEqual(slugify("Perkembangan Solana 2026!"), "perkembangan-solana-2026")
        self.assertTrue(slugify("!!!").startswith("brief-"))

    def test_brief_from_raw_text(self):
        raw = (
            "brief-agent: # Solana Meme Coins\n\n"
            "Solana meme coins stayed volatile through 2026 while launchpads "
            "kept shipping new tokens every day.\n\n"
            "1. **Speed**: fast blocks keep trading cheap.\n"
            "2. Launchpads dominate new launches.\n\n"
            "Sumber:\nhttps://solana.com/\nhttps://en.wikipedia.org/wiki/Solana\n"
        )
        brief = _brief_from_raw_text("Solana meme coin", raw)
        self.assertEqual(brief.title, "Solana Meme Coins")
        self.assertEqual(len(brief.key_points), 2)
        self.assertIn("Speed", brief.key_points[0])
        self.assertEqual(
            brief.citations,
            ["https://solana.com/", "https://en.wikipedia.org/wiki/Solana"],
        )



class AuditRegressionTests(unittest.TestCase):
    def test_summary_is_not_the_title_line(self):
        raw = (
            "A fairly long title about Solana meme coins in 2026 today\n\n"
            "This is the real summary paragraph that the parser should "
            "choose for the brief, not the title above it.\n\n"
            "1. Point one here.\n2. Point two here.\n\n"
            "Sumber:\nhttps://example.com/\n"
        )
        brief = _brief_from_raw_text("topic", raw)
        self.assertIn("title about Solana", brief.title)
        self.assertTrue(brief.summary.startswith("This is the real summary"))

    def test_slugify_never_ends_with_hyphen(self):
        slug = slugify("word " * 30)
        self.assertFalse(slug.endswith("-"), slug)
        self.assertLessEqual(len(slug), 60)

    def test_parse_bing_drops_non_public_targets(self):
        import base64

        def wrapped(target):
            return "a1" + base64.urlsafe_b64encode(target.encode()).decode()

        html = (
            '<li class="b_algo"><h2><a href="https://www.bing.com/ck/a?u='
            + wrapped("http://127.0.0.1:8000/admin")
            + '">Local admin</a></h2></li>'
            '<li class="b_algo"><h2><a href="https://www.bing.com/ck/a?u='
            + wrapped("https://solana.com/learn")
            + '">Solana Learn</a></h2></li>'
        )
        results = tools._parse_bing(html)
        self.assertEqual([r[0] for r in results], ["https://solana.com/learn"])


class AuditRegression2Tests(unittest.TestCase):
    def test_idna_cgnat_sitelocal_space_and_port0_refused(self):
        for url in (
            "http://１２７.0.0.1/",  # fullwidth digits IDNA-map to 127.0.0.1
            "http://127。0。0。1/",  # ideographic dots IDNA-map to 127.0.0.1
            "http://100.64.0.1/",  # CGNAT shared address space, not global
            "http://[fec0::1]/",  # deprecated IPv6 site-local
            "http://exa mple.com/",
            "https://example.com:0/",
        ):
            self.assertFalse(tools._is_public_web_url(url), url)
        self.assertTrue(tools._is_public_web_url("https://münchen.de/"))

    def test_fetch_refuses_hostname_resolving_to_private(self):
        import socket
        from unittest import mock

        def fake_getaddrinfo(host, port, proto=0):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]

        opener = mock.Mock()
        opener.open.side_effect = AssertionError("must not fetch")
        with mock.patch.object(tools.socket, "getaddrinfo", fake_getaddrinfo), \
                mock.patch.object(tools, "_OPENER", opener):
            result = tools.fetch_url("https://lvh.me/admin")
        self.assertIn("FETCH FAILED", result["data"])

    def test_redirect_to_private_resolving_host_refused(self):
        import socket
        import urllib.error
        from unittest import mock

        def fake_getaddrinfo(host, port, proto=0):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.9", port))]

        handler = tools._PublicOnlyRedirectHandler()
        with mock.patch.object(tools.socket, "getaddrinfo", fake_getaddrinfo):
            with self.assertRaises(urllib.error.URLError):
                handler.redirect_request(
                    None, None, 302, "Found", {}, "https://lvh.me/"
                )

    def test_tools_reject_non_string_args_and_http_errors(self):
        import http.client
        from unittest import mock

        self.assertIn("SEARCH FAILED", tools.search_web(123)["data"])
        self.assertIn("FETCH FAILED", tools.fetch_url(["https://example.com"])["data"])
        with mock.patch.object(
            tools, "_get", side_effect=http.client.IncompleteRead(b"partial")
        ):
            self.assertIn(
                "FETCH FAILED", tools.fetch_url("https://example.com/")["data"]
            )
            self.assertIn("SEARCH FAILED", tools.search_web("solana")["data"])

    def test_fetched_pages_cited_before_search_results(self):
        from unittest import mock

        tools.clear_recorded_urls()
        try:
            for i in range(6):
                tools._record_url(f"https://search.example/{i}")
            with mock.patch.object(
                tools,
                "_get",
                return_value=(
                    "<html><body>Readable page text.</body></html>",
                    "https://example.com/final",
                ),
            ):
                tools.fetch_url("https://example.com/start")
            self.assertEqual(tools.fetched_urls(), ["https://example.com/final"])
            citations = _citation_urls(tools.fetched_urls(), tools.recorded_urls())
            self.assertEqual(citations[0], "https://example.com/final")
            self.assertEqual(len(citations), 6)
        finally:
            tools.clear_recorded_urls()

    def test_sanitize_brief_strips_model_urls(self):
        brief = Brief(
            title="Title https://invented.example/x",
            summary="Real summary. See https://invented.example/y for more.",
            key_points=[
                "Point one https://invented.example/z",
                "https://only-url.example/",
                "Point one",
            ],
            citations=["https://invented.example/"],
        )
        clean = _sanitize_brief("topic", brief, ["https://real.example/"])
        self.assertNotIn("invented.example", clean.title)
        self.assertNotIn("invented.example", clean.summary)
        self.assertEqual(clean.key_points, ["Point one"])
        self.assertEqual(clean.citations, ["https://real.example/"])
        empty = _sanitize_brief(
            "My Topic", Brief(title="", summary="", key_points=[], citations=[]), []
        )
        self.assertEqual(empty.title, "My Topic")
        self.assertTrue(empty.summary)

    def test_title_colon_preserved_and_malformed_config_label(self):
        import os
        import tempfile

        raw = (
            "Solana: meme coins explained\n\n"
            "Summary sentence that is definitely longer than forty characters.\n\n"
            "1. Point one is here.\n"
        )
        self.assertEqual(
            _brief_from_raw_text("topic", raw).title,
            "Solana: meme coins explained",
        )
        for content in ("[]", '{"agents": []}', '"just a string"'):
            with tempfile.NamedTemporaryFile(
                "w", suffix=".json", delete=False
            ) as handle:
                handle.write(content)
                path = handle.name
            try:
                self.assertEqual(_model_label_from_config(path), "unknown model")
            finally:
                os.unlink(path)

    def test_parse_bing_dedupes_same_url(self):
        block = (
            '<li class="b_algo"><h2><a href="https://solana.com/learn">'
            "Solana Learn</a></h2></li>"
        )
        self.assertEqual(len(tools._parse_bing(block + block)), 1)

    def test_get_decodes_charset_and_asks_identity_encoding(self):
        import email.message
        import socket
        from unittest import mock

        def fake_getaddrinfo(host, port, proto=0):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

        hdrs = email.message.Message()
        hdrs["Content-Type"] = "text/html; charset=iso-8859-1"

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, _n):
                return "café fermé".encode("iso-8859-1")

            def geturl(self):
                return "https://example.com/"

            headers = hdrs

        captured = {}

        def fake_open(request, timeout=None):
            captured["request"] = request
            return FakeResponse()

        opener = mock.Mock()
        opener.open.side_effect = fake_open
        with mock.patch.object(tools.socket, "getaddrinfo", fake_getaddrinfo), \
                mock.patch.object(tools, "_OPENER", opener):
            text, _final = tools._get("https://example.com/", 5)
        self.assertEqual(text, "café fermé")
        self.assertEqual(
            captured["request"].get_header("Accept-encoding"), "identity"
        )


class AuditRegression3Tests(unittest.TestCase):
    def test_numbered_source_list_is_not_key_points(self):
        raw = (
            "# Solana brief\n\n"
            "Summary paragraph that is definitely longer than forty "
            "characters here.\n\n"
            "1. Real point one about launches.\n"
            "2. Real point two about liquidity.\n\n"
            "Sumber:\n"
            "1. Solana official documentation page\n"
            "2. Wikipedia article on Solana\n"
            "https://solana.com/\n"
        )
        brief = _brief_from_raw_text("topic", raw)
        self.assertEqual(
            brief.key_points,
            [
                "Real point one about launches.",
                "Real point two about liquidity.",
            ],
        )

    def test_conclusion_line_not_swallowed_by_last_point(self):
        raw = (
            "# Title here\n\n"
            "Summary paragraph that is definitely longer than forty "
            "characters here.\n\n"
            "1. Point one is here.\n"
            "2. Point two is here.\n"
            "Kesimpulan: pasar tetap berisiko tinggi untuk investor "
            "ritel tahun ini.\n\n"
            "Sumber:\nhttps://solana.com/\n"
        )
        brief = _brief_from_raw_text("topic", raw)
        self.assertEqual(
            brief.key_points, ["Point one is here.", "Point two is here."]
        )

    def test_long_first_paragraph_is_summary_not_raw_fallback(self):
        raw = (
            "Solana meme coin activity stayed extremely volatile through "
            "2026 as launchpads kept shipping thousands of new tokens "
            "every single day across the network.\n\n"
            "1. Point one is here.\n2. Point two is here.\n\n"
            "Sumber:\nhttps://solana.com/\n"
        )
        brief = _brief_from_raw_text("My Topic", raw)
        self.assertEqual(brief.title, "My Topic")
        self.assertTrue(brief.summary.startswith("Solana meme coin"))
        self.assertNotIn("Point one", brief.summary)
        self.assertNotIn("solana.com", brief.summary)

    def _fetch_with_response(self, body, content_type, encoding=None):
        import email.message
        import socket
        from unittest import mock

        def fake_getaddrinfo(host, port, proto=0):
            return [
                (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))
            ]

        hdrs = email.message.Message()
        if content_type:
            hdrs["Content-Type"] = content_type
        if encoding:
            hdrs["Content-Encoding"] = encoding

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, _n):
                return body

            def geturl(self):
                return "https://example.com/page"

            headers = hdrs

        opener = mock.Mock()
        opener.open.side_effect = lambda request, timeout=None: FakeResponse()
        tools.clear_recorded_urls()
        try:
            with mock.patch.object(
                tools.socket, "getaddrinfo", fake_getaddrinfo
            ), mock.patch.object(tools, "_OPENER", opener):
                result = tools.fetch_url("https://example.com/page")
            return result, tools.fetched_urls()
        finally:
            tools.clear_recorded_urls()

    def test_binary_fetch_refused_and_not_cited_as_read(self):
        # PDF by content type, and binary mislabeled as HTML (NUL bytes):
        # neither may return gibberish nor be recorded as a read page.
        for body, ctype in (
            (b"%PDF-1.7\nstream binarygarbage" * 20, "application/pdf"),
            (b"<html>\x00\x01\x02binary</html>", "text/html"),
        ):
            result, fetched = self._fetch_with_response(body, ctype)
            self.assertIn("FETCH FAILED", result["data"], ctype)
            self.assertEqual(fetched, [], ctype)

    def test_gzipped_html_despite_identity_request_is_decoded(self):
        import gzip

        body = gzip.compress(
            b"<html><body>Readable gzipped page text.</body></html>"
        )
        result, fetched = self._fetch_with_response(
            body, "text/html; charset=utf-8", encoding="gzip"
        )
        self.assertIn("Readable gzipped page text.", result["data"])
        self.assertEqual(fetched, ["https://example.com/page"])

    def test_hidden_markup_not_returned_as_page_text(self):
        # A comment containing ">" used to survive tag-stripping and
        # leak its tail to the model; noscript/template bodies are
        # never rendered either. Only visible text may be cited as read.
        body = (
            b"<html><body><p>Visible page text.</p>"
            b"<!-- note > INJECTED COMMENT TEXT -->"
            b"<noscript>NOSCRIPT TEXT</noscript>"
            b"<template>TEMPLATE TEXT</template>"
            b"<p>More visible text.</p></body></html>"
        )
        result, fetched = self._fetch_with_response(body, "text/html")
        self.assertIn("Visible page text.", result["data"])
        self.assertIn("More visible text.", result["data"])
        for hidden in ("INJECTED", "NOSCRIPT", "TEMPLATE"):
            self.assertNotIn(hidden, result["data"])
        self.assertEqual(fetched, ["https://example.com/page"])

    def test_hidden_markup_spaced_close_and_unterminated(self):
        # "</script >" (spaced close), an unterminated comment, and a
        # script truncated by the read cap leaked hidden text the
        # same way; "<!-->" is a complete empty comment and the
        # visible text after it must survive.
        body = (
            b"<html><body><p>Visible page text.</p>"
            b"<script>var x = 'SPACED CLOSE'</script >"
            b"<!--> <p>After empty comment.</p>"
            b"<!-- unterminated INJECTED TAIL"
        )
        result, _fetched = self._fetch_with_response(body, "text/html")
        self.assertIn("Visible page text.", result["data"])
        self.assertIn("After empty comment.", result["data"])
        self.assertNotIn("SPACED", result["data"])
        self.assertNotIn("INJECTED", result["data"])
        body = b"<p>Visible page text.</p><script>TRUNCATED SCRIPT"
        result, _fetched = self._fetch_with_response(body, "text/html")
        self.assertIn("Visible page text.", result["data"])
        self.assertNotIn("TRUNCATED", result["data"])




class AuditRegression4Tests(unittest.TestCase):
    def test_sources_heading_forms_and_prose_not_truncated(self):
        # "## Sources" / "**Sumber:**" headings must end the key points
        # (numbered source names are not findings), and a summary
        # paragraph starting "Sources of ..." must not truncate them.
        for heading in ("## Sources", "**Sumber:**", "Referensi:"):
            raw = (
                "# Brief title\n\n"
                "Summary paragraph that is definitely longer than forty "
                "characters here.\n\n"
                "1. Real point one about launches.\n"
                "2. Real point two about liquidity.\n\n"
                f"{heading}\n"
                "1. Solana official documentation page\n"
                "2. Wikipedia article on Solana\n"
                "https://solana.com/\n"
            )
            brief = _brief_from_raw_text("topic", raw)
            self.assertEqual(
                brief.key_points,
                [
                    "Real point one about launches.",
                    "Real point two about liquidity.",
                ],
                heading,
            )
        raw = (
            "# Brief title\n\n"
            "Sources of growth in this market include several drivers "
            "that analysts track closely today.\n\n"
            "1. Real point one about launches.\n"
            "2. Real point two about liquidity.\n\n"
            "Sumber:\nhttps://solana.com/\n"
        )
        brief = _brief_from_raw_text("topic", raw)
        self.assertEqual(len(brief.key_points), 2)
        self.assertTrue(brief.summary.startswith("Sources of growth"))


class AuditRegression5Tests(unittest.TestCase):
    def _label_for_base_url(self, base_url):
        import os
        import tempfile

        cfg = {
            "agents": {
                "a": {
                    "provider_config_overrides": {
                        "model": "some-model",
                        "base_url": base_url,
                    }
                }
            },
            "default_agent": "a",
        }
        with tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False
        ) as handle:
            json.dump(cfg, handle)
            path = handle.name
        try:
            return _model_label_from_config(path)
        finally:
            os.unlink(path)

    def test_model_label_not_spoofed_by_lookalike_host_or_path(self):
        # Honest-claim guard: a lookalike host/path must not be labeled
        # "Gemini (free tier)" / "Pollinations (free, no key)".
        for base_url in (
            "https://generativelanguage.googleapis.com.evil.example/v1",
            "https://evil.example/generativelanguage.googleapis.com",
            "https://text.pollinations.ai.evil.example/v1",
        ):
            label = self._label_for_base_url(base_url)
            self.assertNotIn("Gemini", label, base_url)
            self.assertNotIn("Pollinations", label, base_url)
        self.assertIn(
            "Gemini",
            self._label_for_base_url(
                "https://generativelanguage.googleapis.com/v1beta/openai/"
            ),
        )
        self.assertIn(
            "Pollinations",
            self._label_for_base_url("https://text.pollinations.ai/openai/v1"),
        )

    def test_clean_prose_strips_www_urls_too(self):
        # A bare www. address smuggles an unverified source past the
        # citations-only-from-tools rule just like an https:// one.
        cleaned = _clean_prose("See www.invented.example/x for more detail.")
        self.assertNotIn("invented.example", cleaned)

    def test_zone_id_and_empty_username_urls_refused(self):
        for url in (
            "http://[2606:4700:4700::1111%25eth0]/",  # IPv6 zone id = local iface
            "https://@example.com/",  # empty username still a credential slot
        ):
            self.assertFalse(tools._is_public_web_url(url), url)

    def test_non_ascii_topics_get_distinct_deterministic_slugs(self):
        # CJK topics used to all slugify to "brief" and overwrite each
        # other's artifacts.
        first = slugify("人工智能发展")
        second = slugify("加密货币市场")
        self.assertNotEqual(first, second)
        self.assertEqual(first, slugify("人工智能发展"))
        self.assertTrue(first.startswith("brief-"))

    def test_clean_prose_strips_bare_domains_and_emails(self):
        # No scheme/www needed to smuggle a source: "solana.com/learn"
        # and "invented.example" used to pass _clean_prose untouched.
        for text in (
            "See invented.example/x for more detail.",
            "Source: solana.com/learn confirms it.",
            "Mail tips@evil.example for the full report.",
        ):
            cleaned = _clean_prose(text)
            self.assertNotIn("example", cleaned, text)
            self.assertNotIn("solana.com", cleaned, text)
        # Legitimate dotted prose is not a domain and must survive.
        kept = _clean_prose("Node.js shipped version 1.2, e.g. with agents-gemini.json.")
        self.assertIn("Node.js", kept)
        self.assertIn("1.2", kept)
        self.assertIn("agents-gemini.json", kept)

    def test_long_topics_differing_past_char_60_get_distinct_slugs(self):
        # Plain [:60] truncation collided topics that differ only in
        # the tail, so the second run overwrote the first's artifacts.
        base = "solana meme coin trends analysis market outlook weekly report "
        first = slugify(base + "alpha")
        second = slugify(base + "beta")
        self.assertNotEqual(first, second)
        self.assertEqual(first, slugify(base + "alpha"))  # deterministic
        self.assertLessEqual(len(first), 60)
        self.assertFalse(first.endswith("-"), first)

    def test_main_guard_is_after_last_test_class(self):
        # Regression: a test class appended after unittest.main() is
        # silently skipped when the file is run directly (28 vs 29).
        source = Path(__file__).read_text(encoding="utf-8")
        self.assertGreater(
            source.rindex('if __name__ == "__main__":'),
            source.rindex("class AuditRegression"),
        )

class AuditRegression6Tests(unittest.TestCase):
    def test_url_with_whitespace_or_control_refused(self):
        # A search-result href carrying a literal newline passed the
        # public-URL guard (hostname looked fine), was recorded as a
        # citation, and rendered into the Markdown Sources section —
        # injecting a fake heading/source line into the artifact.
        for url in (
            "https://example.com/a b",
            "https://example.com/\n## Sources\n1. https://evil.example/",
            "https://example.com/\tpath",
            "https://exa\x00mple.com/",
        ):
            self.assertFalse(tools._is_public_web_url(url), repr(url))
        self.assertTrue(tools._is_public_web_url("https://example.com/a%20b"))

    def test_clean_prose_strips_bare_ipv4(self):
        # A bare IPv4 (optionally with port/path) smuggles an
        # unverified source past the citations rule like a domain.
        for text in (
            "See 8.8.8.8/admin for details.",
            "Mirror at 203.0.113.9:8080/x today.",
        ):
            cleaned = _clean_prose(text)
            self.assertNotIn("8.8.8.8", cleaned, text)
            self.assertNotIn("203.0.113.9", cleaned, text)
        # Three-part version numbers are not IPs and must survive.
        self.assertIn("1.2.3", _clean_prose("Version 1.2.3 shipped today."))

    def test_clean_prose_strips_unicode_bare_domains(self):
        # IDNA spellings of a bare domain smuggle the same unverified
        # source: Unicode labels and ideographic/fullwidth dots used
        # to pass _clean_prose untouched ("münchen.de", "example。com").
        for text in (
            "See münchen.de for more detail.",
            "Mirror at invented。example/x today.",
            "Mail tips@münchen.de for the report.",
        ):
            cleaned = _clean_prose(text)
            self.assertNotIn("münchen", cleaned, text)
            self.assertNotIn("invented", cleaned, text)
        # Ordinary CJK prose and accented file names are not domains.
        self.assertIn("次の", _clean_prose("これはテストです。次の文です。"))
        self.assertIn("résumé.pdf", _clean_prose("The résumé.pdf was attached."))


class AuditRegression7Tests(unittest.TestCase):
    def test_clean_prose_spares_multi_extension_filenames(self):
        # The middle extension of a multi-extension file name was read
        # as a TLD and stripped, mangling legitimate prose:
        # "See model.onnx.json" became "See.json".
        for name in (
            "model.onnx.json",
            "dump.sql.gz",
            "notes.tar.bz2",
            "settings.yaml.bak",
            "weights.gguf",
            "photo.heic",
        ):
            self.assertIn(name, _clean_prose(f"The {name} was attached."), name)
        # Real bare domains are still stripped.
        self.assertNotIn(
            "solana.com", _clean_prose("See solana.com/learn for detail.")
        )

    def test_clean_prose_strips_localhost_and_inet_aton_addresses(self):
        # Localhost / inet_aton spellings with a port or path smuggle
        # an unverified (even local) source like a bare domain does.
        for text in (
            "See localhost:8080/admin for details.",
            "Mirror at 127.1/admin today.",
            "Mirror at 2130706433/admin today.",
            "Address 0x7f000001 was used.",
            "Panel at [::1]:9000/x today.",
        ):
            cleaned = _clean_prose(text)
            for token in ("localhost", "127.1", "2130706433", "0x7f000001", "::1"):
                self.assertNotIn(token, cleaned, text)
        # The bare word and plain numbers are ordinary prose.
        kept = _clean_prose("The localhost server served 2130706433 users.")
        self.assertIn("localhost", kept)
        self.assertIn("2130706433", kept)

    def test_title_not_taken_from_first_key_point(self):
        # A reply starting straight with its numbered points had the
        # first point duplicated as the title, and the summary fallback
        # dumped the whole points list as the "summary".
        raw = (
            "1. First finding is important here\n"
            "2. Second finding also matters\n\n"
            "Sumber:\nhttps://example.com/a\n"
        )
        brief = _brief_from_raw_text("Topic X", raw)
        self.assertEqual(brief.title, "Topic X")
        self.assertEqual(len(brief.key_points), 2)
        self.assertNotIn("First finding", brief.summary)

    def test_citations_dedupe_spelling_variants_of_same_page(self):
        # Search spelling vs fetched final URL (https + trailing slash
        # redirect, fragment, default port, host case) cited the same
        # page repeatedly and wasted slots under the cap.
        citations = _citation_urls(
            ["https://example.com/a/"],
            [
                "http://example.com/a#frag",
                "https://example.com:443/a",
                "https://EXAMPLE.com/a",
                "https://www.example.com/a",
                "https://example.com/a?x=1",
            ],
        )
        self.assertEqual(
            citations,
            [
                "https://example.com/a/",
                "https://www.example.com/a",
                "https://example.com/a?x=1",
            ],
        )

    def test_key_point_mentioning_http_protocol_is_kept(self):
        # A substring "http" check dropped findings that merely mention
        # the protocol; only items carrying an actual URL are sources.
        raw = (
            "# Brief title\n\n"
            "Summary paragraph that is definitely longer than forty "
            "characters here.\n\n"
            "1. http adoption rose across providers this year.\n"
            "2. HTTPS is now the default everywhere.\n"
            "3. https://example.com/artikel\n\n"
            "Sumber:\nhttps://example.com/a\n"
        )
        brief = _brief_from_raw_text("topic", raw)
        self.assertEqual(
            brief.key_points,
            [
                "http adoption rose across providers this year.",
                "HTTPS is now the default everywhere.",
            ],
        )


class AuditRegression8Tests(unittest.TestCase):
    def test_indonesian_sources_headings_end_key_points(self):
        # Indonesian briefs head the source list "Daftar Pustaka:" /
        # "Rujukan:" / "Sumber-sumber:"; unrecognised, the numbered
        # source names under them were parsed as key points. A prose
        # line merely starting with those words must not truncate.
        for heading in (
            "Daftar Pustaka:",
            "## Daftar Pustaka",
            "Rujukan:",
            "Sumber-sumber:",
            "**Bibliografi:**",
        ):
            raw = (
                "# Judul Brief\n\n"
                "Ringkasan yang cukup panjang untuk menjadi summary "
                "brief ini dengan baik sekali.\n\n"
                "1. Poin pertama tentang topik ini\n"
                "2. Poin kedua tentang topik ini\n\n"
                f"{heading}\n"
                "1. Dokumentasi Solana resmi\n"
                "2. Laporan CoinMarketCap\n"
            )
            brief = _brief_from_raw_text("topik", raw)
            self.assertEqual(
                brief.key_points,
                [
                    "Poin pertama tentang topik ini",
                    "Poin kedua tentang topik ini",
                ],
                heading,
            )
        raw = (
            "# Judul Brief\n\n"
            "Rujukan utama menunjukkan pertumbuhan yang sangat kuat "
            "sepanjang tahun ini di semua sektor.\n\n"
            "1. Poin pertama tentang topik ini\n"
            "2. Poin kedua tentang topik ini\n\n"
            "Sumber:\nhttps://solana.com/\n"
        )
        self.assertEqual(
            len(_brief_from_raw_text("topik", raw).key_points), 2
        )

    def test_citations_dedupe_idna_spelling_of_same_host(self):
        # Search spelled the host in Unicode, the fetched final URL
        # in punycode: same page, cited twice, wasting a cap slot.
        self.assertEqual(
            _verified_citations(
                [
                    "https://münchen.de/artikel",
                    "https://xn--mnchen-3ya.de/artikel",
                    "https://example.com/lain",
                ]
            ),
            ["https://münchen.de/artikel", "https://example.com/lain"],
        )


class AuditRegression9Tests(unittest.TestCase):
    def test_url_with_html_or_backslash_chars_refused(self):
        # `https://example.com/"><svg...>` passed the guard on hostname
        # alone and rendered raw into the Markdown Sources section.
        for url in (
            'https://example.com/"><svg/onload=alert(1)>',
            "https://example.com/<b>x</b>",
            "https://example.com/`code`",
            "https://example.com\\@evil.example/",
            "https://example.com/a|b",
        ):
            self.assertFalse(tools._is_public_web_url(url), url)
        self.assertTrue(
            tools._is_public_web_url("https://example.com/a%22b%3Cc")
        )

    def test_clean_prose_strips_homoglyph_tld_underscore_email_ipv6(self):
        for text, token in (
            ("Visit example.c\u043em today.", "example"),  # Cyrillic о
            ("Mirror at example.\u0440\u0444/x today.", "example"),  # .рф
            ("Mail tips@ex_ample.com for it.", "ex_ample"),
            ("Host [2606:4700:4700::1111]/x end.", "2606"),
            ("Host 2606:4700:4700::1111 end.", "2606"),
        ):
            self.assertNotIn(token, _clean_prose(text), text)
        # CJK prose, file names, and clock times are not addresses.
        self.assertIn("次の", _clean_prose("これはテストです。次の文です。"))
        self.assertIn("résumé.pdf", _clean_prose("The résumé.pdf was attached."))
        self.assertIn("12:30:45", _clean_prose("It shipped at 12:30:45 sharp."))

    def test_render_markdown_cannot_inject_fake_sources(self):
        md = _render_markdown(
            "topic\n## Sources\n1. https://fake.example",
            Brief(title="T", summary="S", key_points=[], citations=[]),
            "model\n## Sources\n1. https://fake2.example",
        )
        self.assertEqual(md.splitlines().count("## Sources"), 1)
        self.assertIn("No sources were returned", md)

    def test_sanitize_caps_unbounded_summary_and_points(self):
        brief = _sanitize_brief(
            "topik",
            Brief(
                title="T",
                summary="kata " * 5000,
                key_points=["poin " * 2000],
                citations=[],
            ),
            [],
        )
        self.assertLessEqual(len(brief.summary), 4000)
        self.assertLessEqual(len(brief.key_points[0]), 1000)


class AuditRegression10Tests(unittest.TestCase):
    def test_hidden_attribute_and_display_none_not_page_text(self):
        # Elements hidden with `hidden` or inline display:none /
        # visibility:hidden are never rendered, but tag-stripping
        # returned their text to the model as page content "actually
        # read" (and the page was then cited first). Nested hidden
        # subtrees must not leak their tail either.
        html = (
            "<html><body><p>Visible page text.</p>"
            "<div hidden>HIDDEN ATTR TEXT</div>"
            '<div style="display: none">DISPLAY NONE TEXT</div>'
            '<p style="visibility:hidden">VISIBILITY TEXT</p>'
            "<div hidden><div>nested</div>HIDDEN TAIL TEXT</div>"
            "<iframe>IFRAME FALLBACK TEXT</iframe>"
            "<p>More visible text.</p></body></html>"
        )
        text = tools._visible_text(html)
        self.assertIn("Visible page text.", text)
        self.assertIn("More visible text.", text)
        for hidden in ("HIDDEN", "DISPLAY NONE", "VISIBILITY", "IFRAME"):
            self.assertNotIn(hidden, text)

    def test_closed_details_dialog_and_zero_size_not_page_text(self):
        # A closed <details> renders only its first <summary>, a
        # <dialog> without `open` is not rendered at all, and inline
        # opacity:0 / font-size:0 text is invisible — all of it used
        # to reach the model as page text "actually read". The open
        # forms and half-opacity text are visible and must survive.
        html = (
            "<p>Visible page text.</p>"
            "<details><summary>SUMMARY LABEL</summary>"
            "<p>CLOSED DETAILS TEXT</p><summary>SECOND SUMMARY</summary>"
            "</details>"
            "<details open><summary>Open label</summary>"
            "<p>OPEN DETAILS TEXT</p></details>"
            "<dialog><p>CLOSED DIALOG TEXT</p></dialog>"
            "<dialog open><p>OPEN DIALOG TEXT</p></dialog>"
            '<p style="opacity:0">OPACITY ZERO TEXT</p>'
            '<p style="opacity: 0.5">HALF OPACITY TEXT</p>'
            '<p style="font-size:0px">FONT ZERO TEXT</p>'
            '<p style="font-size:0.8em">SMALL FONT TEXT</p>'
            "<p>More visible text.</p>"
        )
        text = tools._visible_text(html)
        for visible in (
            "Visible page text.",
            "SUMMARY LABEL",
            "OPEN DETAILS TEXT",
            "OPEN DIALOG TEXT",
            "HALF OPACITY TEXT",
            "SMALL FONT TEXT",
            "More visible text.",
        ):
            self.assertIn(visible, text)
        for hidden in (
            "CLOSED DETAILS",
            "SECOND SUMMARY",
            "CLOSED DIALOG",
            "OPACITY ZERO",
            "FONT ZERO",
        ):
            self.assertNotIn(hidden, text)


if __name__ == "__main__":
    unittest.main()
