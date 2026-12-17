import os

from rich.console import Console

from firstbad.bisect import search
from firstbad.pypi import Release
from firstbad.report_cmd import Approver, draft_comment, read_report
from firstbad.verdict import Status, Verdict


def test_approver_policy():
    code = {"c": "print(1)"}
    console = Console(file=open(os.devnull, "w"))
    a = Approver(console, lambda: code["c"], interactive=False)
    assert a("write_test", {}, "1") and a("list_releases", {}, "2")
    assert a("inspect_package", {}, "2b")
    assert not a("run_test", {"version": "1"}, "3")  # no TTY, no --yes
    assert not a("exec.run", {}, "4")  # anything else is denied
    assert Approver(console, lambda: "x", yes=True)("run_test", {}, "5")


def test_read_report_text_and_file(tmp_path):
    assert read_report("totals are wrong")[1] == "text"
    p = tmp_path / "r.txt"
    p.write_text("from a file")
    assert read_report(str(p)) == ("from a file", str(p))


def test_draft_comment_has_answer_and_test():
    pattern = [Status.CANT_RUN, Status.BUG, Status.OK]
    rel = [Release(f"1.{i}", "", None, False) for i in range(3)]
    res = search("pkg", rel, lambda r: Verdict(r.version, pattern[int(r.version[2])], "x"))
    text = draft_comment(res, "assert False\n", "Fix the total.", "It matches.", "https://x")
    assert "**Fixed in:** 1.2" in text and "> Fix the total." in text
    assert "couldn't run" in text and "1.0" in text and "assert False" in text
