"""The benchmark end to end, small: the command line, every arm, real faults, the report."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from outlast.chaos.runner import ARMS

pytestmark = pytest.mark.slow


def test_runner_smoke(tmp_path):
    out = tmp_path / "run"
    done = subprocess.run(
        [sys.executable, "-m", "outlast.chaos", "--jobs", "40", "--seeds", "1", "--hours", "2", "--settle-hours", "2",
         "--provider", "fixed:0.5", "--clock-speed", "600", "--parallel", "4", "--out", str(out)],
        capture_output=True, text=True, timeout=600,
    )
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    report = json.loads((out / "report.json").read_text())
    assert list(report["arms"]) == list(ARMS) and len(report["runs"]) == len(ARMS)
    assert report["violations"] == [] and report["errors"] == []
    for arm in ("outlast", "outlast_view"):
        counts = report["arms"][arm]["counts"]
        assert counts["lost"] == counts["duplicated"] == counts["wrong"] == 0, report["arms"][arm]
        assert report["arms"][arm]["business_keys"] == 40
    for run in report["runs"]:
        assert run["submissions"] == {"normal": 40, "duplicate": 2, "conflicting": 2}
        assert run["faults_applied"] == {"kill_worker": 1, "kill_sender": 1, "suspend_worker": 1, "partition": 1,
                                         "bystander": 1}
        assert (out / f"seed-1/{run['arm']}/result.json").exists()
    assert len({run["schedule_digest"] for run in report["runs"]}) == 1  # every arm met the same schedule
    page = (out / "report.md").read_text()
    assert "simulation, offline stub provider" in page and all(f"`{arm}`" in page for arm in ARMS)
