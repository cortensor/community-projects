import json
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from delegation_ledger.server import App, make_handler


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.app = App(cls.tmp.name)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(cls.app))
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.tmp.cleanup()

    def call(self, path, body=None):
        url = f"http://127.0.0.1:{self.port}{path}"
        if body is None:
            with urllib.request.urlopen(url, timeout=10) as res:
                return res.status, json.loads(res.read())
        request = urllib.request.Request(
            url, data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=10) as res:
                return res.status, json.loads(res.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def test_routes_and_empty_ledger(self):
        status, data = self.call("/api/routes")
        self.assertEqual(status, 200)
        ids = [r["id"] for r in data["routes"]]
        self.assertIn("cortensor-portal", ids)
        status, data = self.call("/api/ledger")
        self.assertEqual(status, 200)
        self.assertTrue(data["chain"]["ok"])

    def test_short_task_and_missing_key_are_refused_cleanly(self):
        status, data = self.call("/api/runs", {"task": "hi", "route": "ollama"})
        self.assertEqual(status, 400)
        self.assertIn("sentence", data["error"])
        status, data = self.call("/api/runs", {
            "task": "A perfectly reasonable task description here.",
            "route": "cortensor-portal"})
        if status == 400:  # no key in this environment
            self.assertIn("CORTENSOR_API_KEY", data["error"])

    def test_index_serves(self):
        with urllib.request.urlopen(
                f"http://127.0.0.1:{self.port}/", timeout=10) as res:
            html = res.read().decode()
        self.assertIn("Delegation Ledger", html)
        self.assertIn("Task desk", html)


if __name__ == "__main__":
    unittest.main()
