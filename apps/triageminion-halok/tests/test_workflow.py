"""End-to-end smoke tests for the local approval-gated workflow.

These tests inject DeterministicSmokeClassifier.  They verify files, memory,
approval, and deduplication; they are not evidence of a model-backed run.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from triageminion.classifier import DeterministicSmokeClassifier  # noqa: E402
from triageminion.models import TriageProposal  # noqa: E402
from triageminion.workflow import TriageWorkflow  # noqa: E402


def write_issue(directory: Path, issue_id: str, title: str, body: str) -> None:
    payload = {
        "issue_id": issue_id,
        "title": title,
        "body": body,
        "reporter": "test-suite",
    }
    (directory / f"{issue_id}.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )


class WorkflowSmokeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.inbox = root / "inbox"
        self.pending = root / "pending"
        self.outbox = root / "outbox"
        self.memory_path = root / "memory" / "triage_memory.json"
        self.inbox.mkdir(parents=True)

        write_issue(
            self.inbox,
            "ISSUE-001",
            "Login page returns 500 after password reset",
            "After resetting a password, the login page returns HTTP 500 "
            "and users cannot sign in. The browser shows a server error "
            "after a password reset.",
        )
        write_issue(
            self.inbox,
            "ISSUE-002",
            "Feature request: export triage report as CSV",
            "I would like to export the weekly triage report as CSV.",
        )
        write_issue(
            self.inbox,
            "ISSUE-003",
            "Password reset causes login page HTTP 500",
            "Users cannot sign in after a password reset because the login "
            "page shows HTTP 500 server error. This happens after resetting "
            "a password.",
        )
        (self.inbox / "ISSUE-004-malformed.json").write_text(
            '{"issue_id": "ISSUE-004", "title": "broken", ',
            encoding="utf-8",
        )

        self.workflow = TriageWorkflow(
            inbox_dir=self.inbox,
            pending_dir=self.pending,
            outbox_dir=self.outbox,
            memory_path=self.memory_path,
            classifier=DeterministicSmokeClassifier(),
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_scan_stages_proposals_and_detects_duplicate(self) -> None:
        summary = self.workflow.scan()

        self.assertEqual(summary.scanned_files, 4)
        self.assertEqual(summary.valid_issues, 3)
        self.assertEqual(len(summary.invalid_issues), 1)
        self.assertEqual(
            set(summary.proposals_written), {"ISSUE-001", "ISSUE-002", "ISSUE-003"}
        )
        self.assertFalse(self.memory_path.exists())

        duplicate = TriageProposal.model_validate_json(
            (self.pending / "ISSUE-003.json").read_text(encoding="utf-8")
        )
        self.assertEqual(duplicate.decision.duplicate_of, "ISSUE-001")
        self.assertGreater(duplicate.decision.duplicate_confidence, 0.5)

    def test_approval_writes_outbox_and_memory_then_rescan_skips(self) -> None:
        self.workflow.scan()
        record = self.workflow.finalize_from_pending("ISSUE-001", approve=True)

        self.assertEqual(record.final_state, "approved")
        self.assertTrue((self.outbox / "ISSUE-001.json").exists())
        self.assertFalse((self.pending / "ISSUE-001.json").exists())
        self.assertTrue(self.workflow.memory.contains("ISSUE-001"))

        summary = self.workflow.rescan()
        self.assertIn("ISSUE-001", summary.skipped_finalized)
        self.assertNotIn("ISSUE-001", summary.proposals_written)

    def test_approve_all_finalizes_valid_issues(self) -> None:
        summary = self.workflow.scan(approve_all=True)

        self.assertEqual(
            set(summary.approved_written), {"ISSUE-001", "ISSUE-002", "ISSUE-003"}
        )
        self.assertEqual(len(list(self.outbox.glob("*.json"))), 3)
        self.assertEqual(len(self.workflow.memory.items), 3)


if __name__ == "__main__":
    unittest.main()
