import json

from simfix.cli import main
from simfix.workspace import Workspace
from conftest import TASKS


def test_new_wraps_a_failing_design(tmp_path, capsys):
    src = TASKS / "gray_code"
    dest = tmp_path / "my_gray"
    rc = main(["new", str(dest), "--dut", str(src / "dut.v"), "--tb", str(src / "tb.v"),
               "--spec", str(src / "spec.md"), "--title", "my gray"])
    assert rc == 0                                   # baseline fails, so there is work to do
    assert {p.name for p in dest.iterdir()} >= {"dut.v", "tb.v", "spec.md", "task.json"}
    assert json.loads((dest / "task.json").read_text())["title"] == "my gray"
    assert "baseline: fail" in capsys.readouterr().out
    Workspace.create(dest, tmp_path / "runs")        # usable as a run target


def test_new_refuses_non_empty_folder(tmp_path):
    (tmp_path / "x").mkdir()
    (tmp_path / "x" / "keep.v").write_text("")
    try:
        main(["new", str(tmp_path / "x"), "--dut", "a.v", "--tb", "b.v"])
    except SystemExit as e:
        assert "not empty" in str(e)
    else:
        raise AssertionError("expected SystemExit")
