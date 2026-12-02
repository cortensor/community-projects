"""Offline unit & contract tests for PatchScout tools, schemas, and approval gates."""

from __future__ import annotations

import json
from pathlib import Path

from patchscout.fixture import create_demo_pr_fixture
from patchscout.schemas import RiskFinding, TriageReport
from patchscout.tools import (
    TOOL_TRACE_LOG,
    check_test_pairing,
    inspect_git_diff,
    reset_tool_trace,
    scan_hazard_patterns,
)
from patchscout.workflow import HANDOFF_TOOL, make_operator_callback


def test_demo_fixture_and_readonly_tools(tmp_path: Path) -> None:
    reset_tool_trace()
    repo = create_demo_pr_fixture(tmp_path / "sample-pr")

    diff_out = json.loads(inspect_git_diff(str(repo), "HEAD~1"))
    assert diff_out["repo"] == "sample-pr"
    assert "webhook.py" in diff_out["stat"]
    assert "billing_sync.py" in diff_out["stat"]

    hazards = json.loads(scan_hazard_patterns(str(repo)))
    categories = {f["category"] for f in hazards["findings"]}
    assert "command-injection" in categories
    assert "tls-verification-disabled" in categories
    assert "dynamic-eval" in categories
    assert "bare-except" in categories

    pairing = json.loads(check_test_pairing(str(repo)))
    assert "src/billing_sync.py" in pairing["unpaired_source_files"]
    assert "src/webhook.py" not in pairing["unpaired_source_files"]
    assert len(TOOL_TRACE_LOG) == 3


def test_triage_report_pydantic_validation() -> None:
    report = TriageReport(
        decision="BLOCK",
        risk_score=88,
        summary="Critical command injection and TLS bypass detected.",
        findings=[
            RiskFinding(
                severity="HIGH",
                file_path="src/webhook.py:12",
                category="command-injection",
                evidence="subprocess.check_output(hook_cmd, shell=True, text=True)",
                recommendation="Pass an explicit argv list with shell=False.",
            )
        ],
        required_checks=["Remove shell=True", "Add tests for src/billing_sync.py"],
    )
    dumped = json.loads(report.model_dump_json())
    assert dumped["decision"] == "BLOCK"
    assert dumped["risk_score"] == 88


def test_operator_approval_callback_deny_and_allow_once() -> None:
    deny_cb = make_operator_callback(allow_once=False)
    assert deny_cb(HANDOFF_TOOL, {"message": "draft fix"}, "ap-1") is False

    allow_cb = make_operator_callback(allow_once=True)
    assert allow_cb("unexpected_tool", {}, "ap-2") is False
    assert allow_cb(HANDOFF_TOOL, {"message": "draft fix"}, "ap-3") is True
    # Allowance is strictly single-use
    assert allow_cb(HANDOFF_TOOL, {"message": "second call"}, "ap-4") is False
