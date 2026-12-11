"""Offline tests for checks.py against a local HTTP server (python -m unittest)."""

import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

import checks

GOOD = """<!doctype html><html lang="en"><head><title>Acme Granite | Countertops in Cape Cod</title>
<meta name="description" content="Granite and quartz countertops measured, fabricated and installed on Cape Cod.">
<link rel="canonical" href="https://acme.test/"><link rel="icon" href="/f.ico"><link rel="apple-touch-icon" href="/a.png">
<meta property="og:title" content="Acme"><meta property="og:image" content="https://acme.test/og.png">
<script type="application/ld+json">{"@context":"https://schema.org","@graph":[{"@type":"LocalBusiness"},{"@type":"WebSite"}]}</script>
<script type="application/ld+json">{broken</script></head><body><svg><title>Barnstable: 15 minutes</title></svg><h1>Countertops</h1></body></html>"""

FILES = {
    "/": (200, GOOD),
    "/robots.txt": (200, "User-agent: GPTBot\nUser-agent: ClaudeBot\nDisallow: /\n\nUser-agent: *\nDisallow: /admin\nSitemap: {base}/sitemap.xml\n"),
    "/sitemap.xml": (200, "<urlset><url><loc>a</loc></url><url><loc>b</loc></url></urlset>"),
    "/llms.txt": (200, "<!doctype html><html>SPA fallback page that is not a real llms.txt file at all</html>"),
    "/to-missing": (302, "/missing-after-redirect"),
    "/sm.xml": (200, '<sm:urlset xmlns:sm="http://www.sitemaps.org/schemas/sitemap/0.9"><!-- <loc>old</loc> -->'
                     '<sm:url><sm:loc>a</sm:loc></sm:url><url><loc>b</loc></url></sm:urlset>'),
    "/llms-full.txt": (200, "# Acme Granite\n\n> Countertops on Cape Cod. Services, service area and contact for language models."),
}


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        code, body = FILES.get(self.path, (404, "nope"))
        body = body.replace("{base}", f"http://127.0.0.1:{self.server.server_port}").encode()
        self.send_response(code)
        if code in (301, 302):
            self.send_header("Location", body.decode())
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


class ChecksTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def test_page_facts(self):
        f = checks.page_facts(self.base + "/")
        self.assertEqual(f["status"], 200)
        self.assertEqual(f["title"], "Acme Granite | Countertops in Cape Cod")
        self.assertEqual(f["canonical"], "https://acme.test/")
        self.assertEqual(f["lang"], "en")
        self.assertTrue(f["favicon"] and f["apple_touch_icon"])
        self.assertEqual(f["og"]["og:description"], "")
        self.assertEqual(f["json_ld_types"], ["INVALID_JSON_LD", "LocalBusiness", "WebSite"])
        self.assertEqual(f["h1"], ["Countertops"])

    def test_robots_blocks_named_ai_bots_only(self):
        r = checks.robots_facts(self.base)
        self.assertEqual(r["ai_bots_blocked"], ["GPTBot", "ClaudeBot"])
        self.assertFalse(r["wildcard_blocks_all"])
        self.assertEqual(r["sitemaps"], [self.base + "/sitemap.xml"])

    def test_sitemap_counts_urls(self):
        s = checks.sitemap_facts(self.base, [self.base + "/sitemap.xml"])
        self.assertEqual((s["status"], s["url_count"]), (200, 2))

    def test_llms_html_fallback_is_not_ok(self):
        l = checks.llms_facts(self.base)
        self.assertFalse(l["/llms.txt"]["ok"])
        self.assertTrue(l["/llms-full.txt"]["ok"])

    def test_http_error_response_is_closed(self):
        import warnings
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", ResourceWarning)
            code, _, _ = checks.fetch(self.base + "/missing-close-check")
        self.assertEqual(code, 404)
        leaked = [w for w in caught if issubclass(w.category, ResourceWarning)]
        self.assertEqual(leaked, [], [str(w.message) for w in leaked])

    def test_real_404(self):
        self.assertTrue(checks.not_found_facts(self.base)["real_404"])
        FILES["/golive-gate-missing-page-7f3a"] = (200, "soft 404")
        try:
            self.assertFalse(checks.not_found_facts(self.base)["real_404"])
        finally:
            del FILES["/golive-gate-missing-page-7f3a"]


    def _robots(self, body):
        old = FILES["/robots.txt"]
        FILES["/robots.txt"] = (200, body)
        try:
            return checks.robots_facts(self.base)
        finally:
            FILES["/robots.txt"] = old

    def test_robots_wildcard_path_blocks_all(self):
        r = self._robots("User-agent: *\nDisallow: /*\n")
        self.assertTrue(r["wildcard_blocks_all"])
        self.assertEqual(r["ai_bots_blocked"], checks.AI_BOTS)

    def test_robots_named_group_with_allow_wins_over_wildcard(self):
        r = self._robots("User-agent: GPTBot\nAllow: /\n\nUser-agent: ClaudeBot\nDisallow: /private\n\n"
                         "User-agent: *\nDisallow: /\n")
        self.assertNotIn("GPTBot", r["ai_bots_blocked"])
        self.assertNotIn("ClaudeBot", r["ai_bots_blocked"])
        self.assertIn("PerplexityBot", r["ai_bots_blocked"])
        r = self._robots("User-agent: GPTBot\nDisallow: /\nAllow: /$\n")
        self.assertIn("GPTBot", r["ai_bots_blocked"])  # only the home page is allowed

    def test_invalid_url_is_status_zero(self):
        self.assertEqual(checks.fetch("not-a-url")[0], 0)

    def test_redirect_to_404_reports_final_url(self):
        code, final, _ = checks.fetch(self.base + "/to-missing")
        self.assertEqual((code, final), (404, self.base + "/missing-after-redirect"))

    def test_sitemap_counts_prefixed_loc_and_ignores_comments(self):
        s = checks.sitemap_facts(self.base, [self.base + "/sm.xml"])
        self.assertEqual((s["url_count"], s["truncated"]), (2, False))
        self.assertTrue(checks.sitemap_facts(self.base, [self.base + "/sm.xml"], limit=60)["truncated"])

    def test_llms_html_after_leading_comment_is_not_ok(self):
        FILES["/llms.txt"], old = (200, "<!-- built by the CMS -->\n" * 20 + "<!doctype html><html>fallback</html>"), FILES["/llms.txt"]
        try:
            self.assertFalse(checks.llms_facts(self.base)["/llms.txt"]["ok"])
        finally:
            FILES["/llms.txt"] = old


class ReportTest(unittest.TestCase):
    def rows(self, **status):
        return [{"name": n, "status": status.get(n, "pass")} for n in checks.REPORT_CHECKS]

    def test_consistent_report_has_no_problems(self):
        self.assertEqual(checks.report_problems("ready", self.rows(), 200), [])
        self.assertEqual(checks.report_problems("ready_with_warnings", self.rows(og="warn"), 200), [])
        self.assertEqual(checks.report_problems("blocked", self.rows(sitemap="fail"), 200), [])
        self.assertEqual(checks.report_problems("blocked", self.rows(), 500), [])

    def test_missing_duplicate_and_unknown_checks(self):
        rows = self.rows()[1:] + [{"name": "lang", "status": "pass"}, {"name": "speed", "status": "pass"}]
        p = " ".join(checks.report_problems("ready", rows, 200))
        self.assertIn("missing: title", p)
        self.assertIn("duplicate: lang", p)
        self.assertIn("unknown: speed", p)

    def test_verdict_must_follow_blocking_checks(self):
        self.assertTrue(checks.report_problems("ready", self.rows(real_404="fail"), 200))
        self.assertTrue(checks.report_problems("ready", self.rows(llms_txt="warn"), 200))
        self.assertTrue(checks.report_problems("ready_with_warnings", self.rows(), 404))


if __name__ == "__main__":
    unittest.main()
