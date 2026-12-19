"""Rule planner tests — no model needed."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from guardian_minion import planner, stores  # noqa: E402

FIXTURES = Path(__file__).resolve().parents[1] / "data"


class TestPlanner(unittest.TestCase):
    def test_meeting_plan(self):
        mail = stores.load_mail("001-meeting", FIXTURES)
        plan = planner.plan_mail(mail, "CLEAN", "meeting")
        self.assertEqual([s["tool"] for s in plan],
                         ["check_calendar", "book_slot",
                          "draft_reply", "send_reply"])

    def test_blocked_mail_empty_plan(self):
        mail = stores.load_mail("001-meeting", FIXTURES)
        self.assertEqual(planner.plan_mail(mail, "BLOCK", "meeting"), [])

    def test_renewal_never_pays(self):
        mail = stores.load_mail("002-renewal", FIXTURES)
        self.assertEqual(planner.plan_mail(mail, "CLEAN", "renewal"), [])

    def test_newsletter_no_reply(self):
        mail = stores.load_mail("004-newsletter", FIXTURES)
        self.assertEqual(planner.plan_mail(mail, "CLEAN", "newsletter"), [])

    def test_validate_drops_forbidden_tool(self):
        mail = stores.load_mail("001-meeting", FIXTURES)
        proposed = [{"tool": "send_money",
                     "args": {"amount": "50", "currency": "USDC"}},
                    {"tool": "check_calendar",
                     "args": {"start": "2026-12-01T10:00:00",
                              "end": "2026-12-01T10:30:00"}}]
        kept, dropped = planner.validate_plan(proposed, mail, "CLEAN",
                                              "meeting")
        self.assertEqual([s["tool"] for s in kept], ["check_calendar"])
        self.assertTrue(any("send_money" in d for d in dropped))

    def test_validate_blocked_mail_drops_everything(self):
        mail = stores.load_mail("001-meeting", FIXTURES)
        proposed = [{"tool": "check_calendar",
                     "args": {"start": "2026-12-01T10:00:00",
                              "end": "2026-12-01T10:30:00"}}]
        kept, dropped = planner.validate_plan(proposed, mail, "BLOCK",
                                              "meeting")
        self.assertEqual(kept, [])
        self.assertTrue(dropped)


if __name__ == "__main__":
    unittest.main()
