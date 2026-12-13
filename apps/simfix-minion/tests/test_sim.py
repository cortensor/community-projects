import json
import shutil

import pytest

from conftest import TASKS, TASK_NAMES
from simfix.sim import find_tool, run_sim

pytestmark = pytest.mark.skipif(not find_tool("iverilog"), reason="iverilog not installed")


@pytest.mark.parametrize("name", TASK_NAMES)
def test_task_fails_as_shipped(name, tmp_path):
    shutil.copytree(TASKS / name, tmp_path / name)
    r = run_sim(tmp_path / name)
    assert r.status == "fail", r.summary()
    assert r.mismatches and r.mismatch_lines_total >= 1


@pytest.mark.parametrize("name", TASK_NAMES)
def test_reference_fix_passes(name, tmp_path):
    d = tmp_path / name
    shutil.copytree(TASKS / name, d)
    fix = json.loads((d / "task.json").read_text())["mock_fix"]
    p = d / fix["file"]
    text = p.read_text()
    assert text.count(fix["old"]) == 1
    p.write_text(text.replace(fix["old"], fix["new"]))
    r = run_sim(d)
    assert r.status == "pass", r.summary()


def test_compile_error_is_reported(tmp_path):
    d = tmp_path / "broken"
    shutil.copytree(TASKS / "gray_code", d)
    (d / "dut.v").write_text("module bin2gray(input wire [7:0] bin, output wire [7:0] gray); assign gray = ; endmodule\n")
    r = run_sim(d)
    assert r.status == "compile_error"
    assert "COMPILE ERROR" in r.summary()
