"""Unit tests for OpenMinion Triage Agent tools and structured schema."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from src.tools import inspect_manifests, scan_code_risks, scan_repository_layout
from src.triage_agent import ReleaseTriageReport


class TriageToolsTest(unittest.TestCase):
    def test_scan_repository_layout_and_manifests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.md").write_text("# Sample\n", encoding="utf-8")
            (root / "package.json").write_text(
                json.dumps({"name": "demo", "version": "1.0.0", "license": "MIT", "scripts": {"test": "node --test"}}),
                encoding="utf-8",
            )
            (root / "test").mkdir()
            (root / "test" / "app.test.js").write_text("console.log('ok');\n", encoding="utf-8")

            layout = scan_repository_layout(str(root))
            self.assertTrue(layout["has_readme"])
            self.assertEqual(layout["test_file_count"], 1)

            manifests = inspect_manifests(str(root))
            self.assertIn("package.json", manifests["manifests_found"])
            self.assertEqual(manifests["node"]["name"], "demo")

    def test_scan_code_risks_flags_secrets_and_todos(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_pat = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1L2"
            (root / "app.py").write_text(
                f"# TODO: remove debug hook\nTOKEN = '{fake_pat}'\n",
                encoding="utf-8",
            )
            risks = scan_code_risks(str(root))
            self.assertEqual(risks["todo_fixme_count"], 1)
            self.assertEqual(len(risks["secret_pattern_hits"]), 1)
            self.assertEqual(risks["secret_pattern_hits"][0]["kind"], "GitHub PAT")

    def test_release_triage_report_validation(self) -> None:
        report = ReleaseTriageReport(
            project_name="sollens",
            readiness_grade="READY",
            score=92,
            strengths=["Zero runtime dependencies", "7/7 tests passing"],
            risks_and_gaps=[],
            recommended_actions=["Tag v0.1.0 release"],
            executive_summary="Clean zero-dependency Solana developer tool ready for release.",
        )
        self.assertEqual(report.readiness_grade, "READY")
        self.assertEqual(report.score, 92)


if __name__ == "__main__":
    unittest.main()
