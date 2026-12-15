from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from minion_qa.checks import (
    compare_with_previous_qa_run,
    inspect_project_manifest,
    is_github_repo_target,
    probe_provider_config,
    run_bounded_qa_checks,
    scan_secret_hygiene,
)
from minion_qa.ledger import QALedger
from minion_qa.runner import (
    _extract_report_from_text,
    build_deterministic_report,
    run_agent_audit,
    run_api_runtime_audit,
)
from minion_qa.schemas import QAReport
from minion_qa.tools import (
    qa_compare_history,
    qa_execute_tests,
    qa_inspect_manifest,
    qa_probe_provider,
    qa_scan_secrets,
)


class MinionQATests(unittest.TestCase):
    def test_github_target_normalization(self) -> None:
        self.assertEqual(is_github_repo_target("openminion/openminion"), "openminion/openminion")
        self.assertEqual(
            is_github_repo_target("https://github.com/cortensor/community-projects.git"),
            "cortensor/community-projects",
        )
        self.assertIsNone(is_github_repo_target("."))

    def test_manifest_and_secret_hygiene(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.md").write_text("# Demo\n", encoding="utf-8")
            (root / "LICENSE").write_text("MIT\n", encoding="utf-8")
            (root / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")
            (root / ".env.example").write_text("OPENAI_API_KEY=your_api_key_here\n", encoding="utf-8")
            (root / "PROJECTS.yml").write_text("- name: demo\n", encoding="utf-8")
            (root / "STATUS.md").write_text("# Status\n", encoding="utf-8")
            (root / "RELEASE.md").write_text("# Release\n", encoding="utf-8")
            (root / "tests").mkdir()
            (root / "tests" / "test_demo.py").write_text(
                "DUMMY = 'sk-test-1234567890abcdef1234567890'\n", encoding="utf-8"
            )
            (root / "app.py").write_text(
                "import openminion\nSLOT = '0x360894a13ba1a3210667c828492db98dca3e2076cc3735a920a3ca505d382bbc' # eip1967\n",
                encoding="utf-8",
            )

            manifest = inspect_project_manifest(str(root))
            self.assertTrue(manifest["ok"])
            self.assertTrue(manifest["has_readme"])
            self.assertTrue(manifest["has_cortensor_meta"])
            self.assertTrue(manifest["projects_yml_valid"])
            self.assertTrue(manifest["uses_openminion_imports"])

            secrets = scan_secret_hygiene(str(root))
            self.assertTrue(secrets["ok"])
            self.assertEqual(secrets["finding_count"], 0)

            # Real leak outside tests/ must be caught
            (root / "leak.py").write_text("TOKEN = 'ghp_Q9mX2vL8pR4wK7nZ3yB6jT1cF5hD9sA0'\n", encoding="utf-8")
            secrets_bad = scan_secret_hygiene(str(root))
            self.assertGreaterEqual(secrets_bad["finding_count"], 1)
            self.assertEqual(secrets_bad["findings"][0]["severity"], "critical")

    def test_inline_agents_json_secret_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            om = root / ".openminion"
            om.mkdir()
            (om / "agents.json").write_text(
                json.dumps({"providers": {"openai": {"api_key": "sk-live-secret"}}}),
                encoding="utf-8",
            )
            res = scan_secret_hygiene(str(root))
            rules = {f["rule"] for f in res["findings"]}
            self.assertIn("inline_provider_api_key", rules)

    def test_ledger_regression_tracking(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "ledger.db")
            ledger = QALedger(db)
            target = str(Path(tmp) / "proj")
            Path(target).mkdir()

            self.assertFalse(compare_with_previous_qa_run(target, db_path=db)["has_previous"])

            ledger.record_run(
                request_id="qa-1",
                target=target,
                verdict="HOLD",
                score=70,
                summary="First",
                blockers=[],
                report_payload={"score": 70},
                openminion_session_id="sess-1",
                openminion_trace_id="trace-1",
                openminion_run_id="run-1",
            )

            report = build_deterministic_report(target, ledger_path=db)
            self.assertIn("vs HOLD (70/100)", report.regression_delta)
            rows = ledger.list_recent(target=target)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0].openminion_trace_id, "trace-1")

    def test_extract_report_from_prose_and_leaked_envelopes(self) -> None:
        sample = QAReport(
            target="/tmp/demo",
            verdict="SHIP",
            score=95,
            summary="Clean build.",
        )
        raw_json = sample.model_dump_json()

        # 1. Agent-prefixed prose + fenced JSON
        rep1, err1 = _extract_report_from_text(f"qa: Audit complete.\n```json\n{raw_json}\n```")
        self.assertIsNone(err1)
        self.assertIsNotNone(rep1)
        self.assertEqual(rep1.score, 95)

        # 2. Leaked structured fallback tool_calls envelope
        envelope = json.dumps(
            {"tool_calls": [{"name": "respond", "arguments": {"answer": raw_json}}]}
        )
        rep2, err2 = _extract_report_from_text(envelope)
        self.assertIsNone(err2)
        self.assertEqual(rep2.verdict, "SHIP")

    def test_openminion_tool_decorators_and_stamps(self) -> None:
        self.assertEqual(qa_inspect_manifest.tool_decl.min_scope, "READ_ONLY")
        self.assertTrue(qa_inspect_manifest.tool_decl.idempotent)
        self.assertEqual(qa_scan_secrets.tool_decl.min_scope, "READ_ONLY")
        self.assertEqual(qa_probe_provider.tool_decl.min_scope, "READ_ONLY")
        self.assertEqual(qa_compare_history.tool_decl.min_scope, "READ_ONLY")
        # Intentionally NOT READ_ONLY so OpenMinion ActionPolicy asks for approval
        self.assertIsNone(qa_execute_tests.tool_decl.min_scope)
        self.assertTrue(qa_execute_tests.tool_decl.idempotent)

        with tempfile.TemporaryDirectory() as tmp:
            stamped = qa_inspect_manifest(tmp)
            self.assertIn("observed_at", stamped)

    def test_bounded_qa_checks_unittest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tests").mkdir()
            (root / "tests" / "test_ok.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self): self.assertEqual(1, 1)\n",
                encoding="utf-8",
            )
            res = run_bounded_qa_checks(str(root), timeout_seconds=15)
            self.assertTrue(res["ok"])
            self.assertEqual(len(res["steps"]), 2)

    def test_probe_provider_missing_config(self) -> None:
        res = probe_provider_config("/tmp/nonexistent-agents-config-12345.json")
        self.assertFalse(res.reachable)
        self.assertEqual(res.provider, "none")

    def test_run_agent_audit_with_mocked_agent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "ledger.db")
            proj = Path(tmp) / "proj"
            proj.mkdir()
            expected = QAReport(
                target=str(proj),
                verdict="HOLD",
                score=75,
                summary="Mocked Agent QA verdict.",
            )

            class _FakeAgent:
                def __init__(self, **kwargs):
                    self.kwargs = kwargs

                def __enter__(self):
                    return self

                def __exit__(self, exc_type, exc, tb):
                    return False

                def run(self, prompt, timeout_seconds=120.0, approval_callback=None):
                    return SimpleNamespace(
                        output=expected,
                        text=expected.model_dump_json(),
                        session_id="sess-mock",
                        id="trace-mock",
                        run_id="run-mock",
                    )

            with patch("minion_qa.runner.Agent", _FakeAgent):
                outcome = run_agent_audit(str(proj), ledger_path=db)

            self.assertIsNone(outcome.error)
            self.assertIsNotNone(outcome.report)
            self.assertEqual(outcome.report.verdict, "HOLD")
            self.assertEqual(outcome.trace_id, "trace-mock")
            self.assertEqual(len(QALedger(db).list_recent()), 1)


if __name__ == "__main__":
    unittest.main()
