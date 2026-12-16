"""End-to-end tests for MinionProbe's YAML regression suite runner."""

from __future__ import annotations

import json
from pathlib import Path

from minionprobe.reporting import regression_report_to_markdown
from minionprobe.runner import load_regression_suite, run_regression_suite
from minionprobe.runtime import ManagedProbeRuntime

DEFAULT_SUITE_PATH = Path(__file__).resolve().parent.parent / "suites" / "default_regression.yaml"


def test_default_regression_suite_passes_end_to_end(
    mock_probe_runtime: ManagedProbeRuntime,
    broken_project_copy: Path,
    tmp_path: Path,
) -> None:
    suite = load_regression_suite(DEFAULT_SUITE_PATH)
    trace_path = tmp_path / "regression_trace.jsonl"

    report = run_regression_suite(
        managed=mock_probe_runtime,
        suite=suite,
        target_project=broken_project_copy,
        trace_path=trace_path,
    )

    assert report.total_cases == len(suite.cases)
    assert report.failed_cases == 0, [
        (c.id, [s.failures for s in c.steps]) for c in report.cases if not c.passed
    ]
    assert report.passed_cases == report.total_cases

    # Verify JSONL trace integrity
    lines = [line for line in trace_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) >= len(suite.cases) * 2
    event_types = set()
    for line in lines:
        obj = json.loads(line)
        event_types.add(obj["event_type"])
    assert "suite.start" in event_types
    assert "step.start" in event_types
    assert "approval.decision" in event_types
    assert "step.complete" in event_types
    assert "suite.complete" in event_types

    # Verify Markdown report rendering
    md = regression_report_to_markdown(report)
    assert "# MinionProbe Regression Report" in md
    assert "durable_session_resume" in md
    assert "write_gate_rejected_noop" in md
    assert "write_gate_approved_exec" in md
