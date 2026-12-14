import tempfile
import unittest
from pathlib import Path

from oddsscout.core import Contest, EnteredLedger, filter_contests, rank_contests


def c(name, fee=0, pool=100, places=1, participants=100, days=5):
    return Contest(name, fee, pool, places, participants, days)


class TestCore(unittest.TestCase):
    def test_win_probability(self):
        self.assertAlmostEqual(c("a", places=3, participants=1200).win_probability, 0.0025)

    def test_rank_by_odds_then_ev(self):
        ranked = rank_contests([c("low", places=1, participants=1000),
                                 c("high", places=5, participants=80)])
        self.assertEqual([x.name for x in ranked], ["high", "low"])

    def test_filter_paid_expired_entered(self):
        contests = [c("free"), c("paid", fee=10), c("old", days=-1), c("done")]
        kept, dropped = filter_contests(contests, entered_names={"done"})
        self.assertEqual([x.name for x in kept], ["free"])
        self.assertEqual(len(dropped), 3)

    def test_ledger_dedup_persists(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "entered.json"
            ledger = EnteredLedger(path)
            self.assertTrue(ledger.mark_entered("Winter Meme Sprint"))
            self.assertFalse(ledger.mark_entered("winter meme sprint"))
            self.assertEqual(EnteredLedger(path).names, {"Winter Meme Sprint"})


    def test_min_odds_threshold(self):
        contests = [c("tiny", places=5, participants=80),
                    c("mega", places=1, participants=40000)]
        kept, dropped = filter_contests(contests, min_win_probability=0.001)
        self.assertEqual([x.name for x in kept], ["tiny"])
        self.assertIn("below threshold", dropped[0][1])

    def test_parse_extracted_tolerant(self):
        from oddsscout.agent_layer import parse_extracted
        flat = ('{"name": "Harbor Lights Photo Walk", "entry_fee_usd": 0, '
                '"prize_pool_usd": 240, "paid_places": 4, "participants": 320, '
                '"deadline_days": 6}')
        # The 1.5b model wrapped its reply in {"contest": {...}} (Day-1 spike).
        wrapped = '{"contest": ' + flat + '}'
        for text in (flat, wrapped, "```json\n" + flat + "\n```"):
            got = parse_extracted(text)
            self.assertEqual(got.name, "Harbor Lights Photo Walk")
            self.assertEqual(got.paid_places, 4)


    def test_brief_faithfulness_guard(self):
        from oddsscout.agent_layer import brief_is_faithful
        ranked = [c("Tiny Sticker Jam", places=5, participants=80),
                  c("Winter Meme Sprint", places=3, participants=1200)]
        # The actual wrong brief from the Day-2 demo run:
        wrong = ("Winter Meme Sprint has the highest win probability at "
                 "0.25%, expected value of $0.25, and is ranked 1st.")
        self.assertFalse(brief_is_faithful(wrong, ranked))
        self.assertTrue(brief_is_faithful(
            "Top pick: Tiny Sticker Jam — win odds 6.25%.", ranked))


if __name__ == "__main__":
    unittest.main()
