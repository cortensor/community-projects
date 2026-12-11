from contextlib import closing, redirect_stdout
from io import StringIO
import tempfile
import unittest
from pathlib import Path

from care_relay import advance, assign, board, connect, LABELS


class BoardTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.db = connect(self.root)
        self.addCleanup(self.db.close)
        self.output = StringIO()

    def test_declined_assignment_is_not_saved(self):
        with redirect_stdout(self.output):
            assign(self.db, "wednesday", {"transport": "Alex"}, lambda _: "no")
            board(self.db)
        self.assertIn("No assigned tasks.", self.output.getvalue())

    def test_uncovered_assignment_cannot_be_approved(self):
        with redirect_stdout(self.output):
            assign(self.db, "thursday", {"escort": None}, lambda _: self.fail("prompted"))
            board(self.db)
        self.assertIn("No assigned tasks.", self.output.getvalue())

    def test_reminder_and_persistent_status(self):
        with redirect_stdout(self.output):
            assign(self.db, "wednesday", {"transport": "Alex"}, lambda _: "APPROVE")
            board(self.db)
        self.assertIn("Reminder: awaiting acceptance", self.output.getvalue())
        self.assertFalse(advance(self.db, 1, "complete"))
        self.assertTrue(advance(self.db, 1, "accept"))
        self.assertFalse(advance(self.db, 1, "accept"))
        self.assertTrue(advance(self.db, 1, "complete"))
        with closing(connect(self.root)) as reopened:
            with redirect_stdout(StringIO()) as output:
                board(reopened)
        self.assertIn("Alex | done", output.getvalue())
        self.assertNotIn("Reminder:", output.getvalue())


class BoardRobustnessTests(BoardTests):
    def test_board_survives_unknown_task_key(self):
        # A row written outside LABELS (e.g. by an older version) must not crash.
        self.db.execute(
            "INSERT INTO tasks(day, task, person, status) VALUES ('wednesday', 'newtask', 'Alex', 'pending')"
        )
        self.db.commit()
        with redirect_stdout(self.output):
            board(self.db)
        self.assertIn("newtask", self.output.getvalue())
