"""Offline tests for triage.py — no network, no model, no API key.

Run from the project root:

    .venv/bin/python -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pydantic import ValidationError

import triage

FIXTURE = Path(__file__).parent / "fixtures" / "github_issues.json"


def load_payload() -> list[dict]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


class ParseGithubIssuesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.issues = triage.parse_github_issues(load_payload())
        self.by_number = {issue["number"]: issue for issue in self.issues}

    def test_pull_requests_are_dropped(self) -> None:
        self.assertNotIn(923, self.by_number)
        self.assertEqual(len(self.issues), 3)

    def test_fields_are_normalized(self) -> None:
        issue = self.by_number[922]
        self.assertEqual(issue["author"], "BekdauletBol")
        self.assertEqual(
            issue["labels"], ["bug", "area:config", "status:awaiting-contributor"]
        )
        self.assertEqual(issue["created_at"], "2026-12-01T21:57:58Z")
        self.assertTrue(issue["url"].endswith("/issues/922"))
        self.assertIn("Steps to reproduce", issue["body_excerpt"])

    def test_null_body_becomes_empty_excerpt(self) -> None:
        self.assertEqual(self.by_number[915]["body_excerpt"], "")

    def test_long_body_is_truncated(self) -> None:
        excerpt = self.by_number[900]["body_excerpt"]
        self.assertEqual(len(excerpt), triage.BODY_EXCERPT_CHARS)
        self.assertTrue(excerpt.startswith("TRACE-START"))

    def test_single_issue_parse(self) -> None:
        payload = load_payload()
        issue_item = next(i for i in payload if i["number"] == 922)
        parsed = triage.parse_github_issues([issue_item])
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["number"], 922)

    def test_single_pr_item_parses_to_nothing(self) -> None:
        payload = load_payload()
        pr_item = next(i for i in payload if i["number"] == 923)
        self.assertEqual(triage.parse_github_issues([pr_item]), [])


class VerdictSchemaTests(unittest.TestCase):
    def test_valid_verdict_parses(self) -> None:
        verdict = triage.IssueVerdict(
            number=922,
            category="bug",
            priority="P1",
            rationale="Profile lookup crashes the first run.",
            needs_info=False,
            draft_reply="Thanks for the report — we can reproduce this.",
        )
        self.assertEqual(verdict.category, "bug")

    def test_invalid_category_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            triage.IssueVerdict(
                number=1,
                category="urgent",
                priority="P1",
                rationale="x",
                needs_info=False,
                draft_reply="y",
            )

    def test_invalid_priority_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            triage.IssueVerdict(
                number=1,
                category="bug",
                priority="P9",
                rationale="x",
                needs_info=False,
                draft_reply="y",
            )

    def test_batch_round_trip(self) -> None:
        batch = triage.TriageBatch(
            verdicts=[
                {
                    "number": 915,
                    "category": "feature",
                    "priority": "P2",
                    "rationale": "Manual consolidate command requested.",
                    "needs_info": True,
                    "draft_reply": "Could you share your use case?",
                }
            ]
        )
        restored = triage.TriageBatch.model_validate(batch.model_dump())
        self.assertEqual(restored.verdicts[0].number, 915)
        self.assertTrue(restored.verdicts[0].needs_info)


class SubmitVerdictsToolTests(unittest.TestCase):
    """The phase-4 verdict channel: verdicts return through the typed
    submit_verdicts tool, whose args model is the function-calling
    schema. All offline — the decorated function is called directly."""

    def setUp(self) -> None:
        triage.verdict_store.clear()
        triage.verdict_submissions.clear()

    def tearDown(self) -> None:
        triage.verdict_store.clear()
        triage.verdict_submissions.clear()

    @staticmethod
    def _verdict(number: int, **overrides) -> dict:
        verdict = {
            "number": number,
            "category": "bug",
            "priority": "P1",
            "rationale": "r",
            "needs_info": False,
            "draft_reply": "d",
        }
        verdict.update(overrides)
        return verdict

    def test_submit_stores_validated_verdicts(self) -> None:
        result = json.loads(
            triage.submit_verdicts(
                verdicts=[self._verdict(922), self._verdict(915, category="feature")]
            )
        )
        self.assertEqual(result, {"received": 2, "numbers": [922, 915]})
        self.assertEqual([v.number for v in triage.verdict_store], [922, 915])
        self.assertTrue(
            all(isinstance(v, triage.IssueVerdict) for v in triage.verdict_store)
        )
        self.assertEqual(len(triage.verdict_submissions), 1)

    def test_invalid_verdict_is_rejected_and_store_untouched(self) -> None:
        triage.submit_verdicts(verdicts=[self._verdict(922)])
        with self.assertRaises(ValidationError):
            triage.submit_verdicts(verdicts=[self._verdict(915, category="urgent")])
        # Validation happens before any mutation: the good batch survives.
        self.assertEqual([v.number for v in triage.verdict_store], [922])
        self.assertEqual(len(triage.verdict_submissions), 1)

    def test_resubmission_replaces_the_batch(self) -> None:
        triage.submit_verdicts(verdicts=[self._verdict(922)])
        triage.submit_verdicts(verdicts=[self._verdict(915)])
        self.assertEqual([v.number for v in triage.verdict_store], [915])
        self.assertEqual(len(triage.verdict_submissions), 2)

    def test_tool_args_model_carries_the_verdict_schema(self) -> None:
        # The @tool decorator builds the function-calling args model from
        # the signature; the nested verdict schema must survive into it,
        # and the model must enforce it before the tool body ever runs.
        model = triage.submit_verdicts.tool_args_model
        parsed = model.model_validate({"verdicts": [self._verdict(922)]})
        self.assertIsInstance(parsed.verdicts[0], triage.IssueVerdict)
        with self.assertRaises(ValidationError):
            model.model_validate({"verdicts": [self._verdict(922, priority="P9")]})
        schema = json.dumps(model.model_json_schema())
        for field in ("category", "priority", "rationale", "needs_info", "draft_reply"):
            self.assertIn(field, schema)

    def test_assembler_consumes_stored_verdicts(self) -> None:
        issues = triage.parse_github_issues(load_payload())
        triage.submit_verdicts(
            verdicts=[
                self._verdict(
                    922,
                    rationale="Profile lookup crashes the first run.",
                    draft_reply="Thanks for the report — we can reproduce this.",
                ),
                self._verdict(
                    915,
                    category="feature",
                    priority="P2",
                    needs_info=True,
                    rationale="Manual consolidate command requested.",
                    draft_reply="Could you share your use case?",
                ),
            ]
        )
        report = triage.assemble_report(
            "openminion/openminion",
            issues,
            list(triage.verdict_store),
            "2026-12-02T00:00:00Z",
        )
        self.assertIn("2 issue(s) triaged", report)
        self.assertIn("### #922", report)
        self.assertIn("Needs info: yes", report)


class AssembleReportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.issues = triage.parse_github_issues(load_payload())
        self.verdicts = [
            triage.IssueVerdict(
                number=915,
                category="feature",
                priority="P2",
                rationale="Manual consolidate command requested.",
                needs_info=True,
                draft_reply="Could you share your use case?",
            ),
            triage.IssueVerdict(
                number=922,
                category="bug",
                priority="P1",
                rationale="Profile lookup crashes the first run.",
                needs_info=False,
                draft_reply="Thanks for the report — we can reproduce this.",
            ),
        ]
        self.report = triage.assemble_report(
            "openminion/openminion",
            self.issues,
            self.verdicts,
            "2026-12-02T00:00:00Z",
        )

    def test_header_and_summary(self) -> None:
        self.assertIn("# Issue triage — openminion/openminion", self.report)
        self.assertIn("2 issue(s) triaged", self.report)
        self.assertIn("| #922 |", self.report)
        self.assertIn("| bug | P1 | no |", self.report)

    def test_verdicts_sorted_by_priority(self) -> None:
        # P1 (#922) must appear in Details before P2 (#915).
        self.assertLess(self.report.index("### #922"), self.report.index("### #915"))

    def test_details_include_rationale_and_draft_reply(self) -> None:
        self.assertIn("Profile lookup crashes the first run.", self.report)
        self.assertIn("> Thanks for the report — we can reproduce this.", self.report)
        self.assertIn("Needs info: yes", self.report)


class StateStoreTests(unittest.TestCase):
    def test_new_issue_detection_and_marking(self) -> None:
        issues = triage.parse_github_issues(load_payload())
        state: dict = {"repos": {}}
        fresh = triage.new_issues(issues, state, "openminion/openminion")
        self.assertEqual(len(fresh), 3)

        verdicts = [
            triage.IssueVerdict(
                number=issue["number"],
                category="other",
                priority="P3",
                rationale="r",
                needs_info=False,
                draft_reply="d",
            )
            for issue in issues
        ]
        triage.mark_triaged(state, "openminion/openminion", verdicts, "2026-12-02T00:00:00Z")
        self.assertEqual(
            triage.new_issues(issues, state, "openminion/openminion"), []
        )

    def test_state_is_per_repo(self) -> None:
        issues = triage.parse_github_issues(load_payload())
        state: dict = {"repos": {}}
        verdicts = [
            triage.IssueVerdict(
                number=922, category="bug", priority="P1",
                rationale="r", needs_info=False, draft_reply="d",
            )
        ]
        triage.mark_triaged(state, "openminion/openminion", verdicts, "2026-12-02T00:00:00Z")
        remaining = triage.new_issues(issues, state, "other/repo")
        self.assertEqual(len(remaining), 3)


if __name__ == "__main__":
    unittest.main()
