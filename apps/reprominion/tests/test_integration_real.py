"""Live model integration test. Gated: set REPROMINION_REAL_MODEL=1.

Requires a configured OpenMinion provider (see scripts/setup_provider.sh) and a
cached sandbox venv for openminion==0.1.27 (the first real run installs it).
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from reprominion.models import Verdict
from reprominion.github_issue import parse_issue_ref
from reprominion.runtime_info import describe_runtime, ensure_provider_key
from reprominion.workflow import ReproWorkflow

pytestmark = pytest.mark.integration


@pytest.mark.skipif(
    os.environ.get("REPROMINION_REAL_MODEL") != "1",
    reason="set REPROMINION_REAL_MODEL=1 to run the live-model integration test",
)
def test_real_model_reproduces_openminion_issue_1219():
    info = describe_runtime()
    ensure_provider_key(info)
    workspace = Path(
        os.environ.get("REPROMINION_INTEGRATION_WORKSPACE", Path(__file__).resolve().parents[1])
    ).resolve()
    ref = parse_issue_ref("1219")
    workflow = ReproWorkflow(
        workspace,
        ref,
        version="0.1.27",
        max_attempts=2,
        timeout_s=60.0,
        turn_timeout_s=150.0,
        enable_skill=False,
        enable_memory=False,
        enable_verifier=True,
    )
    report = workflow.run()
    assert report.verdict == Verdict.REPRODUCED, report.reason
    out_dir = workflow.out_dir
    for name in ("repro.py", "REPORT.md", "verdict.json", "run.log", "issue.json"):
        assert (out_dir / name).exists(), name
    payload = __import__("json").loads((out_dir / "verdict.json").read_text(encoding="utf-8"))
    assert payload["verdict"] == "REPRODUCED"
    assert payload["package"] == "openminion"
    assert payload["version"] == "0.1.27"
