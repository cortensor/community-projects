import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from delegation_ledger.agent_runner import fetch_reference_text, parse_brief
from delegation_ledger.ledger import Ledger
from delegation_ledger.providers import ROUTES, write_config
from delegation_ledger.signals import extract_signals, suggested_priority


def file_one(ledger, task="Fix the webhook WH-502 duplicates", decision="approved"):
    return ledger.file_receipt(
        task=task, route="ollama", model="qwen2.5:1.5b",
        session_id="s1", run_id="r1",
        brief={"verdict": "accept", "priority": "high", "summary": "s",
               "next_steps": ["a"], "risks": []},
        tool_log=[{"tool": "search_ledger", "args": ["webhook"],
                   "result_preview": "none", "seconds": 0.01}],
        signals={"word_count": 6}, stats={"llm_calls": 8}, decision=decision)


class SignalsTest(unittest.TestCase):
    def test_extracts_codes_money_dates_urls(self):
        s = extract_signals(
            "Error WH-502 since Tuesday, $1,400 lost, see https://example.com/a")
        self.assertIn("WH-502", s.error_codes)
        self.assertTrue(s.money)
        self.assertIn("Tuesday", s.dates)
        self.assertEqual(s.urls, ["https://example.com/a"])
        self.assertEqual(suggested_priority(s), "high")

    def test_empty_text(self):
        s = extract_signals("")
        self.assertEqual(s.word_count, 0)
        self.assertEqual(suggested_priority(s), "low")


class LedgerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ledger = Ledger(Path(self.tmp.name) / "ledger.db")

    def tearDown(self):
        self.tmp.cleanup()

    def test_chain_links_and_verifies(self):
        first = file_one(self.ledger)
        second = file_one(self.ledger, task="Second task about invoices",
                          decision="rejected")
        self.assertEqual(second["prev_hash"], first["proof_hash"])
        result = self.ledger.verify_chain()
        self.assertTrue(result["ok"])
        self.assertEqual(result["checked"], 2)

    def test_tampering_breaks_verification(self):
        receipt = file_one(self.ledger)
        conn = sqlite3.connect(Path(self.tmp.name) / "ledger.db")
        conn.execute("UPDATE receipts SET task = 'edited' WHERE id = ?",
                     (receipt["id"],))
        conn.commit()
        result = self.ledger.verify_chain()
        self.assertFalse(result["ok"])
        self.assertEqual(result["broken_at"], receipt["id"])

    def test_decision_must_be_real(self):
        with self.assertRaises(ValueError):
            file_one(self.ledger, decision="maybe")

    def test_search_and_filter(self):
        file_one(self.ledger)
        file_one(self.ledger, task="Invoice export is slow", decision="rejected")
        self.assertEqual(len(self.ledger.list(query="webhook")), 1)
        self.assertEqual(len(self.ledger.list(decision="rejected")), 1)
        self.assertTrue(self.ledger.search_text("webhook duplicates"))


class BriefParseTest(unittest.TestCase):
    def test_headed_brief(self):
        brief = parse_brief(
            "openminion: Verdict: accept\nPriority: urgent\n"
            "Summary: Duplicates are charging merchants twice.\n"
            "Next steps:\n- Pause retries\n- Refund duplicates\n"
            "Risks:\n- Chargebacks\n",
            {"word_count": 20, "urgency_score": 2})
        self.assertEqual(brief["verdict"], "accept")
        self.assertEqual(brief["priority"], "urgent")
        self.assertEqual(brief["next_steps"], ["Pause retries", "Refund duplicates"])
        self.assertEqual(brief["risks"], ["Chargebacks"])

    def test_fallback_is_labelled(self):
        brief = parse_brief("Some unstructured model rambling.",
                            {"word_count": 20, "urgency_score": 3,
                             "error_codes": [], "urls": [], "money": [],
                             "dates": [], "urgency_hits": []})
        self.assertIn("fallback", brief["verdict_source"])
        self.assertEqual(brief["priority"], "urgent")


class ProviderConfigTest(unittest.TestCase):
    def test_cortensor_portal_config_names_key_env_not_value(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_config(ROUTES["cortensor-portal"], tmp)
            text = path.read_text()
            self.assertIn("CORTENSOR_API_KEY", text)
            self.assertIn("https://api.cortensor.app/v1", text)
            self.assertIn("oss-20b", text)

    def test_all_routes_present(self):
        for route_id in ("ollama", "cortensor-portal", "cortensor-router",
                         "openrouter", "openai", "echo"):
            self.assertIn(route_id, ROUTES)


class FetchGuardTest(unittest.TestCase):
    def test_refuses_non_http_and_private_hosts(self):
        self.assertIn("Refused", fetch_reference_text("file:///etc/passwd"))
        self.assertIn("Refused", fetch_reference_text("http://127.0.0.1:8765/"))


if __name__ == "__main__":
    unittest.main()
