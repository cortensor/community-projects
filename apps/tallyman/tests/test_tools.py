import pytest

from tallyman import tools
from tallyman.models import Check, IssueCase, ProbeRun, Thread

CASE = IssueCase(number=857, title="t", url="u", acceptance_note="verify close", r_prev="0.1.24", r_fix="0.1.25")
THREAD = Thread(number=857, title="t", url="u", body="report")


def by_name(box):
    return {f.__name__: f for f in box.build()}


@pytest.fixture
def fake_pkg(tmp_path, monkeypatch):
    root = tmp_path / "openminion"
    (root / "modules").mkdir(parents=True)
    (root / "modules" / "store.py").write_text("def close():\n    cleanup_temp_root()\n", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("outside", encoding="utf-8")
    monkeypatch.setattr(tools, "package_root", lambda version: root)
    return root


def test_read_source_stays_inside_the_installed_package(fake_pkg):
    f = by_name(tools.CaseTools(case=CASE, thread=THREAD))
    assert "cleanup_temp_root" in f["tally_read_source"]("0.1.25", "modules/store.py")
    with pytest.raises(ValueError):
        f["tally_read_source"]("0.1.25", "../secret.txt")
    assert "version must be one of" in f["tally_read_source"]("0.1.20", "modules/store.py")


def test_grep_source_reports_hits(fake_pkg):
    f = by_name(tools.CaseTools(case=CASE, thread=THREAD))
    assert f["tally_grep_source"]("0.1.24", r"cleanup_\w+") == "modules/store.py:2: cleanup_temp_root()"


def test_trial_budget_and_approval_policy(monkeypatch):
    calls = []

    def fake_pair(prev, fix, script, timeout=0):
        calls.append(script)
        mk = lambda v, ok: ProbeRun(version=v, platform="p", checks=[Check(id="c1", passed=ok, bug_specific=True)])
        return mk(prev, False), mk(fix, True)

    monkeypatch.setattr(tools.sandbox, "run_pair", fake_pair)
    box = tools.CaseTools(case=CASE, thread=THREAD, max_trials=2)
    f = by_name(box)
    assert box.approval_callback("tally_trial_run", {}, "a1") is True
    assert box.approval_callback("tally_post_report", {}, "a2") is False  # nothing outward is allowed
    assert box.approval_callback("tally_submit_probe", {}, "a4") is True
    out = f["tally_trial_run"]("print('CHECK {}')")
    assert "| c1 | True | here | FAIL" in out and "PASS" in out
    assert "would be ACCEPTED" in out
    f["tally_trial_run"]("x")
    assert "budget exhausted" in f["tally_trial_run"]("y")
    assert len(calls) == 2
    assert box.approval_callback("tally_trial_run", {}, "a3") is True  # the tool itself refuses past its budget


def test_submit_requires_check_lines():
    box = tools.CaseTools(case=CASE, thread=THREAD)
    f = by_name(box)
    assert f["tally_submit_probe"]("print('hi')", "s").startswith("rejected")
    assert box.submitted is None
    f["tally_submit_probe"]("print('CHECK {}')", "verifies close")
    assert box.submitted["summary"] == "verifies close"


def test_read_budget_forces_a_trial(fake_pkg):
    box = tools.CaseTools(case=CASE, thread=THREAD, first_read_budget=2)
    f = by_name(box)
    f["tally_grep_source"]("0.1.25", "close")
    f["tally_read_source"]("0.1.25", "modules/store.py")
    assert f["tally_read_source"]("0.1.25", "modules/store.py").startswith("Read budget reached")


def test_rescue_script_takes_the_last_probe_block():
    from tallyman.agent import rescue_script
    text = "Here it is:\n```python\nprint('x')\n```\nand\n```python\nprint('CHECK ' + '{}')\nprint('DONE')\n```"
    assert rescue_script(text).startswith("print('CHECK '")
    assert rescue_script("no code") is None


def test_submit_rejects_probe_without_defect_check(monkeypatch):
    def fake_pair(prev, fix, script, timeout=0):
        mk = lambda v: ProbeRun(version=v, platform="p", checks=[Check(id="c1", passed=True, bug_specific=False)])
        return mk(prev), mk(fix)
    monkeypatch.setattr(tools.sandbox, "run_pair", fake_pair)
    box = tools.CaseTools(case=CASE, thread=THREAD)
    f = by_name(box)
    out = f["tally_trial_run"]("print('CHECK {}')")
    assert "no bug_specific check at all" in out
    assert f["tally_submit_probe"]("print('CHECK {}')", "s").startswith("rejected: this probe has no bug_specific")


def test_render_fix_diff_puts_tests_first_and_respects_budget():
    diff = ("diff --git a/src/x.py b/src/x.py\n+code\n"
            "diff --git a/tests/test_x.py b/tests/test_x.py\n+def test_contract(): pass\n")
    out = tools.render_fix_diff([(800, diff)])
    assert out.index("tests/test_x.py") < out.index("src/x.py")
    small = tools.render_fix_diff([(800, diff)], budget=60)
    assert "omitted, answer budget reached" in small
