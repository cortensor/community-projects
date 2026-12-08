"""OpenMinion tool-function tests (direct calls; no runtime needed)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from regimedesk import tools
from regimedesk.schemas import RegimeBriefing

METRICS_JSON = json.dumps(
    {
        "btc_dominance_pct": 55.3,
        "eth_dominance_pct": 10.25,
        "total_market_cap_usd": 1_716_000_000_000.0,
        "market_cap_change_24h_pct": 0.07,
        "stablecoin_market_cap_usd": 264_000_000_000.0,
        "total_volume_24h_usd": 91_000_000_000.0,
        "volume_change_24h_pct": 9.1,
        "last_updated": "2026-12-08T02:00:00.000Z",
    }
)
BREADTH_JSON = json.dumps(
    {
        "sample_size": 100,
        "advancers_pct": 46.0,
        "median_change_24h_pct": -0.03,
        "top_gainers": [],
        "top_losers": [],
    }
)


def valid_briefing() -> dict:
    return {
        "regime": "Risk-Off",
        "confidence": "low",
        "headline": "Risk-Off (low confidence): test briefing.",
        "evidence": ["BTC dominance 55.3%."],
        "signal_votes": ["btc_dominance=55.3% (risk-off) — capital hiding in BTC"],
        "what_changed": "First briefing on record.",
        "skeptic_summary": "Counter-case recorded.",
        "desk_response": "Desk keeps the call.",
        "watch_items": ["BTC dominance crossing 55%."],
        "saved": False,
        "disclaimer": "Research aid only — not financial advice. Verify before acting.",
    }


class TestClassifyTool(unittest.TestCase):
    def test_classify_happy_path(self) -> None:
        result = json.loads(tools.classify_regime(METRICS_JSON, BREADTH_JSON))
        self.assertEqual(result["regime"], "Risk-Off")
        self.assertEqual(len(result["votes"]), 4)

    def test_classify_rejects_bad_json_instructively(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            tools.classify_regime("not json", BREADTH_JSON)
        self.assertIn("fetch_global_metrics", str(ctx.exception))

    def test_classify_rejects_missing_fields(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            tools.classify_regime("{}", BREADTH_JSON)
        self.assertIn("unchanged", str(ctx.exception))


class TestSaveAndRecall(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        tools.configure(Path(self.tmp.name))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_save_then_recall(self) -> None:
        result = json.loads(tools.save_briefing(json.dumps(valid_briefing())))
        self.assertTrue(result["saved"])
        recall = json.loads(tools.recall_briefings(limit=3))
        self.assertEqual(len(recall["previous_briefings"]), 1)
        self.assertEqual(recall["previous_briefings"][0]["regime"], "Risk-Off")

    def test_save_marks_saved_true_in_store(self) -> None:
        tools.save_briefing(json.dumps(valid_briefing()))
        stored = json.loads(
            (Path(self.tmp.name) / "briefings.jsonl").read_text(encoding="utf-8")
        )
        self.assertTrue(stored["saved"])

    def test_save_rejects_schema_violation(self) -> None:
        bad = valid_briefing()
        bad["regime"] = "Sideways"
        with self.assertRaises(ValueError) as ctx:
            tools.save_briefing(json.dumps(bad))
        self.assertIn("RegimeBriefing schema", str(ctx.exception))

    def test_recall_empty_store(self) -> None:
        recall = json.loads(tools.recall_briefings())
        self.assertEqual(recall["previous_briefings"], [])


class TestSchema(unittest.TestCase):
    def test_briefing_schema_accepts_valid(self) -> None:
        briefing = RegimeBriefing.model_validate(valid_briefing())
        self.assertEqual(briefing.regime, "Risk-Off")

    def test_briefing_schema_rejects_bad_confidence(self) -> None:
        bad = valid_briefing()
        bad["confidence"] = "certain"
        with self.assertRaises(Exception):
            RegimeBriefing.model_validate(bad)


if __name__ == "__main__":
    unittest.main()
