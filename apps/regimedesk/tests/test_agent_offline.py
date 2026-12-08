"""End-to-end offline integration tests.

The full three-phase workflow runs on the real OpenMinion runtime with the
scripted local model; CoinMarketCap is replaced by captured live fixtures
so the suite is deterministic and network-free. Everything else — tools,
approvals, sessions, typed output, delegation, store — executes for real.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from regimedesk import agent as agent_module
from regimedesk import cmc, regime

FIXTURES = Path(__file__).parent / "fixtures"


def fixture_metrics() -> cmc.GlobalMetrics:
    payload = json.loads((FIXTURES / "global_metrics.json").read_text(encoding="utf-8"))
    return cmc.parse_global_metrics(payload)


def fixture_listings() -> list[cmc.Listing]:
    payload = json.loads((FIXTURES / "listings_top100.json").read_text(encoding="utf-8"))
    return cmc.parse_listings(payload)


class OfflineRunBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.project_dir = Path(cls.tmp.name) / "project"
        cls.project_dir.mkdir(parents=True)
        cls.store_dir = Path(cls.tmp.name) / "briefings"
        cls.expected = regime.classify(
            fixture_metrics(), regime.compute_breadth(fixture_listings())
        )
        cls.patches = [
            mock.patch.object(cmc, "fetch_global_metrics", lambda **kw: fixture_metrics()),
            mock.patch.object(
                cmc, "fetch_listings", lambda limit=100, **kw: fixture_listings()
            ),
        ]
        for patcher in cls.patches:
            patcher.start()

    @classmethod
    def tearDownClass(cls) -> None:
        for patcher in cls.patches:
            patcher.stop()
        cls.tmp.cleanup()

    def run_briefing(self, *, store_dir: Path, approval_mode: str):
        return agent_module.run_briefing(
            project_dir=self.project_dir,
            store_dir=store_dir,
            provider="scripted",
            approval_mode=approval_mode,
            timeout_seconds=180.0,
        )


class TestApprovedRun(OfflineRunBase):
    def test_full_workflow_saves_and_recalls(self) -> None:
        first = self.run_briefing(store_dir=self.store_dir, approval_mode="yes")

        self.assertFalse(first.fallback_used)
        self.assertEqual(first.skeptic_error, "")
        self.assertEqual(first.briefing["regime"], self.expected.regime)
        self.assertEqual(first.briefing["confidence"], self.expected.confidence)
        self.assertTrue(first.briefing["saved"])
        self.assertNotIn("unavailable", first.briefing["skeptic_summary"].lower())
        self.assertIn("Skeptic check", first.markdown)
        self.assertIn("Signal votes", first.markdown)

        approvals = [a for a in first.approvals if a["tool"] == "save_briefing"]
        self.assertEqual(len(approvals), 1)
        self.assertTrue(approvals[0]["approved"])

        store_file = self.store_dir / "briefings.jsonl"
        records = [
            json.loads(line)
            for line in store_file.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["regime"], self.expected.regime)
        self.assertTrue(records[0]["saved"])

        # Second run in the same session/store must recall the first.
        second = self.run_briefing(store_dir=self.store_dir, approval_mode="yes")
        self.assertIn("previous briefing", second.briefing["what_changed"])
        records = [
            json.loads(line)
            for line in store_file.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        self.assertEqual(len(records), 2)


class TestDeniedRun(OfflineRunBase):
    def test_denied_save_persists_nothing(self) -> None:
        denied_store = Path(self.tmp.name) / "denied-briefings"
        report = self.run_briefing(store_dir=denied_store, approval_mode="no")

        self.assertTrue(report.approval_denied)
        self.assertFalse(report.briefing["saved"])
        self.assertEqual(report.briefing["regime"], self.expected.regime)
        self.assertIn("denied at the approval gate", report.markdown)
        self.assertFalse((denied_store / "briefings.jsonl").exists())

        approvals = [a for a in report.approvals if a["tool"] == "save_briefing"]
        self.assertEqual(len(approvals), 1)
        self.assertFalse(approvals[0]["approved"])


if __name__ == "__main__":
    unittest.main()
