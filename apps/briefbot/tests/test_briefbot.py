"""Unit tests for BriefBot's deterministic parts (no model needed).

The model path (Agent.run with Ollama) is covered by the live demo run,
not by these tests — a 1.5B local model is slow and nondeterministic.
Run:  python -m pytest tests/ -q   (or: python -m unittest discover -s tests)
"""
import http.server
import threading
import unittest
from datetime import date

from briefbot.app import Brief, days_left, fetch_page

FAKE_BOUNTY_HTML = """<html><head><title>Test Bounty</title>
<style>body { color: red; }</style></head><body>
<h1>Test Bounty 2026</h1><script>var x = 1;</script>
<p>Prize pool: $1,150 in test tokens.</p>
<p>Submission deadline: December 18, 2026.</p>
<p>Entry is free. Build a small agent.</p>
</body></html>"""


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = FAKE_BOUNTY_HTML.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class TestFetchPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def test_strips_tags_scripts_and_styles(self):
        text = fetch_page(f"http://127.0.0.1:{self.port}/")
        self.assertIn("Test Bounty 2026", text)
        self.assertIn("$1,150", text)
        self.assertIn("December 18, 2026", text)
        self.assertNotIn("<h1>", text)
        self.assertNotIn("var x = 1;", text)
        self.assertNotIn("color: red;", text)

    def test_truncates_long_pages(self):
        long_html = "<html><body><p>" + ("word " * 5000) + "</p></body></html>"
        handler = _Handler
        orig = handler.do_GET

        def _long(self):
            body = long_html.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        handler.do_GET = _long
        try:
            text = fetch_page(f"http://127.0.0.1:{self.port}/")
        finally:
            handler.do_GET = orig
        self.assertLessEqual(len(text), 12_000)


class TestDaysLeft(unittest.TestCase):
    def test_known_dates(self):
        self.assertEqual(days_left("2026-12-18", today=date(2026, 11, 15)), 33)
        self.assertEqual(days_left("2026-11-15", today=date(2026, 11, 15)), 0)
        self.assertEqual(days_left("2026-11-14", today=date(2026, 11, 15)), -1)

    def test_unknown_and_bad_input(self):
        self.assertIsNone(days_left(None))
        self.assertIsNone(days_left(""))
        self.assertIsNone(days_left("not-a-date"))
        self.assertIsNone(days_left("December 18, 2026"))


class TestBriefSchema(unittest.TestCase):
    def test_valid_brief(self):
        b = Brief(
            title="Test Bounty",
            prize_usd=1150.0,
            deadline_iso="2026-12-18",
            requirements=["Build an agent", "Demo video"],
            risks=["Awards are discretionary"],
            verdict="worth_building",
            summary="A free $1,150 bounty for a small agent.",
        )
        self.assertEqual(b.prize_usd, 1150.0)
        self.assertEqual(b.verdict, "worth_building")

    def test_defaults_allow_unknowns(self):
        b = Brief(title="Mystery", verdict="needs_more_info", summary="No details yet.")
        self.assertIsNone(b.prize_usd)
        self.assertIsNone(b.deadline_iso)
        self.assertEqual(b.requirements, [])


if __name__ == "__main__":
    unittest.main()
