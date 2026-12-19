"""Edge-behaviour tests: quarantine, change detection, reject path.

All tests use the deterministic smoke classifier (or a wrapper that
fails on demand).  They verify local workflow behaviour only; they are
not evidence of a model-backed run.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from triageminion.classifier import (  # noqa: E402
    ClassificationError,
    DeterministicSmokeClassifier,
)
from triageminion.models import (  # noqa: E402
    QuarantineRecord,
    TriageProposal,
)
from triageminion.workflow import TriageWorkflow  # noqa: E402


def write_issue(directory: Path, issue_id: str, title: str, body: str) -> None:
    payload = {
        "issue_id": issue_id,
        "title": title,
        "body": body,
        "reporter": "test-suite",
    }
    (directory / f"{issue_id}.json").write_text(json.dumps(payload), encoding="utf-8")


class FailOnIssue:
    """Classifier wrapper that raises ClassificationError for one issue."""

    def __init__(self, failing_id: str) -> None:
        self.failing_id = failing_id
        self.inner = DeterministicSmokeClassifier()

    def classify(self, issue, duplicate_candidates):
        if issue.issue_id == self.failing_id:
            raise ClassificationError(
                issue.issue_id, attempts=2, last_error="no JSON (stubbed)"
            )
        return self.inner.classify(issue, duplicate_candidates)


class WorkflowEdgesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.inbox = root / "inbox"
        self.pending = root / "pending"
        self.outbox = root / "outbox"
        self.quarantine = root / "quarantine"
        self.memory_path = root / "memory" / "triage_memory.json"
        self.inbox.mkdir(parents=True)
        write_issue(
            self.inbox,
            "ISSUE-001",
            "Login page returns 500 after password reset",
            "After resetting a password, the login page returns HTTP 500 "
            "and users cannot sign in.",
        )
        write_issue(
            self.inbox,
            "ISSUE-002",
            "Feature request: export triage report as CSV",
            "I would like to export the weekly triage report as CSV.",
        )
        (self.inbox / "ISSUE-009-malformed.json").write_text(
            '{"issue_id": "ISSUE-009", "title": ', encoding="utf-8"
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def make_workflow(self, classifier=None) -> TriageWorkflow:
        return TriageWorkflow(
            inbox_dir=self.inbox,
            pending_dir=self.pending,
            outbox_dir=self.outbox,
            memory_path=self.memory_path,
            quarantine_dir=self.quarantine,
            classifier=classifier or DeterministicSmokeClassifier(),
        )

    def test_malformed_is_quarantined_and_scan_continues(self) -> None:
        workflow = self.make_workflow()
        summary = workflow.scan()

        self.assertEqual(set(summary.proposals_written), {"ISSUE-001", "ISSUE-002"})
        self.assertEqual(len(summary.invalid_issues), 1)
        records = list(self.quarantine.glob("*.error.json"))
        self.assertEqual(len(records), 1)
        record = QuarantineRecord.model_validate_json(
            records[0].read_text(encoding="utf-8")
        )
        self.assertEqual(record.kind.value, "invalid_issue")
        self.assertIn("ISSUE-009", record.source_file)

    def test_classification_failure_is_quarantined_not_fatal(self) -> None:
        workflow = self.make_workflow(FailOnIssue("ISSUE-002"))
        summary = workflow.scan()

        self.assertEqual(summary.proposals_written, ["ISSUE-001"])
        self.assertEqual(len(summary.classification_errors), 1)
        self.assertIn("ClassificationError", summary.classification_errors[0].error)
        records = list(self.quarantine.glob("*.error.json"))
        kinds = {
            QuarantineRecord.model_validate_json(p.read_text(encoding="utf-8")).kind.value
            for p in records
        }
        self.assertEqual(kinds, {"invalid_issue", "classification_failure"})
        self.assertFalse((self.pending / "ISSUE-002.json").exists())

    def test_changed_pending_issue_is_restaged(self) -> None:
        workflow = self.make_workflow()
        workflow.scan()
        write_issue(
            self.inbox,
            "ISSUE-002",
            "Documentation: how to export the triage report",
            "The docs do not explain how to export the weekly report.",
        )
        summary = workflow.rescan()

        self.assertEqual(summary.restaged_changed, ["ISSUE-002"])
        proposal = TriageProposal.model_validate_json(
            (self.pending / "ISSUE-002.json").read_text(encoding="utf-8")
        )
        self.assertEqual(proposal.issue.title, "Documentation: how to export the triage report")
        self.assertEqual(proposal.decision.category.value, "documentation")

    def test_changed_finalized_issue_is_flagged_not_reopened(self) -> None:
        workflow = self.make_workflow()
        workflow.scan()
        workflow.finalize_from_pending("ISSUE-001", approve=True)
        write_issue(
            self.inbox,
            "ISSUE-001",
            "Login page returns 500 after password reset (updated)",
            "Updated details: it also affects the mobile app sign-in.",
        )
        summary = workflow.rescan()

        self.assertEqual(summary.changed_finalized, ["ISSUE-001"])
        self.assertNotIn("ISSUE-001", summary.skipped_finalized)
        self.assertFalse((self.pending / "ISSUE-001.json").exists())

    def test_reject_finalizes_to_outbox_and_memory(self) -> None:
        workflow = self.make_workflow()
        workflow.scan()
        record = workflow.finalize_from_pending("ISSUE-002", approve=False)

        self.assertEqual(record.final_state.value, "rejected")
        self.assertTrue((self.outbox / "ISSUE-002.json").exists())
        self.assertTrue(workflow.memory.contains("ISSUE-002"))

    def test_rescan_stages_only_new_issues(self) -> None:
        workflow = self.make_workflow()
        workflow.scan()
        write_issue(
            self.inbox,
            "ISSUE-006",
            "Question: how do webhook retries work?",
            "How do I configure webhook retries and see the schedule?",
        )
        summary = workflow.rescan()

        self.assertEqual(summary.proposals_written, ["ISSUE-006"])
        self.assertEqual(summary.restaged_changed, [])


if __name__ == "__main__":
    unittest.main()
