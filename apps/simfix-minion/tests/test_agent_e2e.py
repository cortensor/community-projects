"""End to end through the real OpenMinion 0.1.26 runtime, with the scripted mock as the model."""
import hashlib
import json

import pytest

from conftest import TASKS, TASK_NAMES
from simfix.agent import run_fix
from simfix.sim import find_tool

pytestmark = pytest.mark.skipif(not find_tool("iverilog"), reason="iverilog not installed")


def _sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


@pytest.mark.parametrize("name", TASK_NAMES)
def test_fix_loop_with_policy_gate(name, mock_fix, tmp_path):
    before_hash = _sha(TASKS / name / "dut.v")
    seen = []

    def approve(tool, args, approval_id):
        seen.append((tool, args))
        return True

    rec = run_fix(TASKS / name, config_path=mock_fix["config"], approve=approve, runs_dir=tmp_path)
    assert rec.outcome == "fixed", rec.error
    assert rec.verified_fixed and rec.testbench_untouched
    assert rec.before["status"] == "fail" and rec.after["status"] == "pass"
    # the write tool was gated by OpenMinion's policy exactly once, with the real arguments
    assert [t for t, _ in seen] == ["propose_patch"]
    assert seen[0][1]["file"] == "dut.v"
    # read-only tools ran without asking; the workflow order is what the instructions ask for
    names = [c["tool"] for c in rec.tool_calls]
    assert names[:4] == ["run_testbench", "read_spec", "read_source", "propose_patch"]
    assert names.count("run_testbench") >= 2 and "ask_reviewer" in names
    # the reviewer (separate runtime) really ran its tools and returned a structured verdict
    review = [c for c in rec.tool_calls if c["tool"] == "ask_reviewer"][0]["result"]
    assert review["verdict"] == "accept"
    assert rec.agent_report and rec.agent_report["status"] == "fixed"
    # the task itself was never modified
    assert _sha(TASKS / name / "dut.v") == before_hash
    data = json.loads((tmp_path / rec.workspace.split("/")[-1] / "record.json").read_text())
    assert data["outcome"] == "fixed"


def test_declined_patch_is_not_applied(mock_fix, tmp_path):
    rec = run_fix(TASKS / "gray_code", config_path=mock_fix["config"], approve=lambda *a: False,
                  runs_dir=tmp_path)
    assert rec.outcome == "declined"
    assert rec.after["status"] == "fail"
    assert "propose_patch" not in [c["tool"] for c in rec.tool_calls]
    assert rec.diff == ""


def test_second_attempt_after_wrong_patch(mock_wrong_first, tmp_path):
    rec = run_fix(TASKS / "sat_add8", config_path=mock_wrong_first["config"], approve=lambda *a: True,
                  runs_dir=tmp_path)
    assert rec.outcome == "fixed"
    assert len(rec.approvals) == 2
    names = [c["tool"] for c in rec.tool_calls]
    assert names.count("propose_patch") == 2


def test_without_reviewer(mock_fix, tmp_path):
    rec = run_fix(TASKS / "onehot_check", config_path=mock_fix["config"], approve=lambda *a: True,
                  runs_dir=tmp_path, use_reviewer=False)
    assert rec.outcome == "fixed"
    assert "ask_reviewer" not in [c["tool"] for c in rec.tool_calls]
