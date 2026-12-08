"""Briefing store (JSONL memory) tests."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from regimedesk import store


class TestStore(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.store_dir = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_read_empty_store(self) -> None:
        self.assertEqual(store.read_briefings(store_dir=self.store_dir), [])

    def test_append_and_read_newest_first(self) -> None:
        store.append_briefing({"regime": "Neutral", "headline": "first"}, self.store_dir)
        store.append_briefing({"regime": "Risk-Off", "headline": "second"}, self.store_dir)
        records = store.read_briefings(limit=3, store_dir=self.store_dir)
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["headline"], "second")
        self.assertIn("saved_at", records[0])

    def test_limit_respected(self) -> None:
        for index in range(5):
            store.append_briefing({"regime": "Neutral", "n": index}, self.store_dir)
        records = store.read_briefings(limit=2, store_dir=self.store_dir)
        self.assertEqual([r["n"] for r in records], [4, 3])

    def test_corrupt_lines_skipped(self) -> None:
        path = store.store_path(self.store_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"regime": "Neutral"}\nnot json\n\n', encoding="utf-8")
        records = store.read_briefings(store_dir=self.store_dir)
        self.assertEqual(len(records), 1)

    def test_summarize_change(self) -> None:
        self.assertIn("First briefing", store.summarize_change("Risk-Off", []))
        previous = [{"regime": "Risk-Off", "saved_at": "2026-12-08T00:00:00+00:00"}]
        self.assertIn("unchanged", store.summarize_change("Risk-Off", previous))
        changed = store.summarize_change("Risk-On", previous)
        self.assertIn("Risk-Off", changed)
        self.assertIn("Risk-On", changed)


if __name__ == "__main__":
    unittest.main()
