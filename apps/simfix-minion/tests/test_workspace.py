import pytest

from conftest import TASKS
from simfix.workspace import Workspace, WorkspaceError


def test_workspace_is_a_copy(tmp_path):
    ws = Workspace.create(TASKS / "gray_code", tmp_path)
    original = (TASKS / "gray_code" / "dut.v").read_text()
    ws.apply_replace("dut.v", "(bin << 1)", "(bin >> 1)")
    assert (TASKS / "gray_code" / "dut.v").read_text() == original
    assert "(bin >> 1)" in (ws.work / "dut.v").read_text()
    assert "-    assign gray = bin ^ (bin << 1);" in ws.combined_diff()


def test_rejects_paths_outside_workspace(tmp_path):
    ws = Workspace.create(TASKS / "gray_code", tmp_path)
    for bad in ("../task.json", "../../etc/passwd", "/etc/passwd.v"):
        with pytest.raises(WorkspaceError):
            ws.resolve(bad)


def test_testbench_is_read_only(tmp_path):
    ws = Workspace.create(TASKS / "gray_code", tmp_path)
    with pytest.raises(WorkspaceError, match="testbench"):
        ws.apply_replace("tb.v", "integer", "reg")


def test_old_text_must_match_once(tmp_path):
    ws = Workspace.create(TASKS / "gray_code", tmp_path)
    with pytest.raises(WorkspaceError, match="0 times"):
        ws.apply_replace("dut.v", "no such text", "x")
    with pytest.raises(WorkspaceError, match="times"):
        ws.apply_replace("dut.v", "bin", "x")  # appears many times


def test_task_json_is_not_copied(tmp_path):
    ws = Workspace.create(TASKS / "gray_code", tmp_path)
    assert not (ws.work / "task.json").exists()
