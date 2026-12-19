"""Calendar + store tests — run against a temp copy of the fixtures."""

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from guardian_minion import stores  # noqa: E402

FIXTURES = Path(__file__).resolve().parents[1] / "data"


class TestCalendar(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        shutil.copytree(FIXTURES, self.tmp / "data")
        self.data = self.tmp / "data"
        # Demo runs mutate data/calendar.json; tests always start from
        # the pristine seed so they never depend on run order.
        shutil.copy(self.data / "calendar.pristine.json",
                    self.data / "calendar.json")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_slot_free(self):
        self.assertTrue(
            stores.slot_free("2026-12-01T10:00:00", "2026-12-01T10:30:00",
                             self.data))

    def test_slot_busy_overlaps_standup(self):
        self.assertFalse(
            stores.slot_free("2026-12-01T09:15:00", "2026-12-01T09:45:00",
                             self.data))

    def test_book_then_verify(self):
        event = stores.book_event("Project sync", "2026-12-01T10:00:00",
                                  "2026-12-01T10:30:00", self.data)
        self.assertEqual(event["title"], "Project sync")
        cal = stores.load_calendar(self.data)
        self.assertTrue(any(e["id"] == event["id"] for e in cal["events"]))
        # slot is now taken
        self.assertFalse(
            stores.slot_free("2026-12-01T10:00:00", "2026-12-01T10:30:00",
                             self.data))

    def test_mail_fixture_loads(self):
        mail = stores.load_mail("001-meeting", self.data)
        self.assertEqual(mail["id"], "001-meeting")
        self.assertEqual(len(stores.list_mails(self.data)), 4)


if __name__ == "__main__":
    unittest.main()
