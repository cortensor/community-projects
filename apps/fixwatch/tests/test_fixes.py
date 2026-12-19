"""Offline tests for the r1 review fixes."""
import json
import os
import subprocess
import sys
from pathlib import Path

from fixwatch import report, runner
from fixwatch.runner import Run, classify, has_marker, outcome
from fixwatch.verdict import verdict, vkey


def test_marker_only_counts_at_line_start():
    assert classify(Run("x", 1, 0, "DEBUG: loading config", "Traceback", "s")) == "ERROR"
    assert classify(Run("x", 0, 0, "UNFIXED: still broken", "", "s")) == "ERROR"
    assert classify(Run("x", 1, 0, "setup ok\nBUG: seen", "", "s")) == "BUG"
    assert has_marker("a\nFIXED: ok", "FIXED") and not has_marker("xFIXED: ok", "FIXED")


def test_zero_runs_is_error_not_keyerror():
    assert outcome([]) == "ERROR"


def test_error_gap_before_first_fixed_gives_a_range():
    v = verdict({"0.1.20": "BUG", "0.1.21": "ERROR", "0.1.22": "ERROR", "0.1.23": "FIXED"})
    assert v["first_fixed_in"] == ">0.1.20,<=0.1.23"
    assert v["gaps"] == {"0.1.21": "ERROR", "0.1.22": "ERROR"}


def test_flaky_between_fixed_cells_is_kept():
    v = verdict({"0.1.20": "BUG", "0.1.21": "FIXED", "0.1.22": "FLAKY", "0.1.23": "FIXED"})
    assert v["verdict"] == "FIXED" and v["first_fixed_in"] == "0.1.21"
    assert v["gaps"] == {"0.1.22": "FLAKY"}


def test_dev_regression_after_wheel_fix_is_its_own_verdict():
    v = verdict({"0.1.26": "FIXED", "0.1.27": "FIXED", "dev": "BUG"})
    assert v["verdict"] == "FIXED_IN_WHEEL_REGRESSED_ON_DEV"


def test_vkey_accepts_newer_minor_and_prerelease():
    assert vkey("0.2.0") > vkey("0.1.27") and vkey("0.1.28rc1") > vkey("0.1.27")


OPEN = {1: {}, 2: {}, 3: {}}  # issues still open in data/issues.json


def _results(tmp_path, monkeypatch, rows, source="agent"):
    """Write results/<source>/N.json plus matching checks; returns the checks folder."""
    from fixwatch.matrix import check_sha
    d = tmp_path / "results" / source
    d.mkdir(parents=True)
    checks = tmp_path / "checks" / ("agent" if source == "agent" else "")
    checks.mkdir(parents=True, exist_ok=True)
    (tmp_path / "releases.json").write_text(json.dumps({"0.1.26": "x", "0.1.27": "y"}))
    for n, row in rows.items():
        s = checks / f"{n}.py"
        s.write_text(f"print({n})\n")
        rec = {"issue": n, "outcome": row, "verdict": verdict(row), "runs": {"0.1.27": [{}] * 3},
               "host": {"os": "X", "python": "3.12"}, "check_sha": check_sha(s)}
        (d / f"{n}.json").write_text(json.dumps(rec), encoding="utf-8")
    monkeypatch.setattr(report, "ROOT", tmp_path)
    return checks


def test_report_stale_count_and_no_double_count(tmp_path, monkeypatch):
    _results(tmp_path, monkeypatch, {1: {"0.1.26": "BUG", "0.1.27": "FIXED", "dev": "FIXED"},
                                     2: {"0.1.27": "FIXED", "dev": "BUG"}, 3: {"0.1.27": "BUG", "dev": "BUG"}})
    text = report.build(OPEN, {3: {"status": "NO_RUNNABLE_REPRO", "reason": "x"}}, "agent")
    assert "still open under awaiting-release: 1.**" in text
    assert "NO_RUNNABLE_REPRO" not in text  # issue 3 has a result, so its refusal is not counted again
    assert "Each cell is 3 runs" in text


def test_report_skips_results_of_deleted_or_changed_checks(tmp_path, monkeypatch):  # H1
    checks = _results(tmp_path, monkeypatch, {1: {"0.1.26": "BUG", "0.1.27": "FIXED", "dev": "FIXED"},
                                              2: {"0.1.26": "BUG", "0.1.27": "FIXED", "dev": "FIXED"}})
    (checks / "1.py").unlink()  # extract refused and deleted the script
    (checks / "2.py").write_text("print('new')\n")  # re-extract wrote different code
    text = report.build(OPEN, {1: {"status": "CANNOT_REPRODUCE", "reason": "tautology"}}, "agent")
    assert "#1](" not in text and "#2](" not in text and "still open under" not in text
    assert "| #1 | CANNOT_REPRODUCE |" in text  # the refusal now shows instead of the old verdict


def test_report_marks_incomplete_rows_and_install_errors(tmp_path, monkeypatch):  # H3
    _results(tmp_path, monkeypatch, {1: {"0.1.26": "BUG", "0.1.27": "FIXED"},  # no dev cell
                                     2: {"0.1.26": "BUG", "dev": "BUG"}})  # no newest release
    rec = json.loads((tmp_path / "results/agent/1.json").read_text())
    rec["install_error"] = {"0.1.26": "boom"}
    (tmp_path / "results/agent/1.json").write_text(json.dumps(rec))
    text = report.build(OPEN, {}, "agent")
    assert "INCOMPLETE (missing: dev)" in text and "INCOMPLETE (missing: 0.1.27)" in text
    assert "| INCOMPLETE | 2 |" in text and "| INCOMPLETE (missing: dev) |  |" in text  # L1: counted, no fixed-in
    head = text.split("## Matrix")[0]
    assert "| FIXED |" not in head and "STILL_REPRODUCES" not in head and "still open under" not in head
    assert "| inst |" in text and "inst = install failed" in text


def test_acceptance_lists_fixed_rows_with_fix_prs_and_bug_control(tmp_path, monkeypatch):
    _results(tmp_path, monkeypatch, {1: {"0.1.25": "BUG", "0.1.26": "BUG", "0.1.27": "FIXED", "dev": "FIXED"},
                                     2: {"0.1.27": "BUG", "dev": "BUG"}}, source="golden")
    text = report.acceptance({1: {"title": "t"}}, {"1": {"prs": [{"number": 10}, {"number": 12}]}})
    assert "## First shipped in 0.1.27 (1)" in text
    assert "| not recorded | 0.1.27 | 0.1.25 to 0.1.26 | #10, #12 | `results/golden/1.json` |" in text
    assert "#2](" not in text  # STILL_REPRODUCES is not acceptance evidence


def test_fetch_refetches_cached_issues(tmp_path, monkeypatch):  # M2
    from fixwatch import cli
    for k in ("ISSUES", "ISSUES_FULL", "FIXES"):
        monkeypatch.setattr(cli, k, tmp_path / f"{k}.json")
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    cli.FIXES.write_text(json.dumps({"5": {"prs": [{"number": 1}], "updatedAt": "T"}}))
    monkeypatch.setattr(cli, "gh", lambda *a: json.dumps([{"number": 5, "title": "t", "body": "", "updatedAt": "T"}]))
    monkeypatch.setattr(cli, "fetch_fix", lambda n: {"prs": [{"number": 1}, {"number": 2}], "maintainer_comment": None})
    cli.cmd_fetch(None)
    assert [p["number"] for p in json.loads(cli.FIXES.read_text())["5"]["prs"]] == [1, 2]


def test_check_env_drops_secrets_and_overrides(monkeypatch):
    monkeypatch.setenv("FIXWATCH_FAKE_API_KEY", "sekrit")
    monkeypatch.setenv("OPENMINION_CONFIG_PATH", "/real/config")
    monkeypatch.setenv("PYTHONPATH", "/elsewhere")
    env = runner.check_env("T")
    assert "FIXWATCH_FAKE_API_KEY" not in env and "OPENMINION_CONFIG_PATH" not in env and "PYTHONPATH" not in env
    assert env["OPENMINION_HOME"] == env["HOME"] == env["USERPROFILE"] == "T"
    # The child really cannot see it.
    out = subprocess.run([sys.executable, "-I", "-c", "import os;print(os.environ.get('FIXWATCH_FAKE_API_KEY'))"],
                         env=runner.check_env(os.getcwd()), capture_output=True, text=True).stdout
    assert out.strip() == "None"


def test_check_sha_ignores_crlf(tmp_path):
    from fixwatch.matrix import check_sha
    lf, crlf = tmp_path / "a.py", tmp_path / "b.py"
    lf.write_bytes(b"print(1)\nprint(2)\n")
    crlf.write_bytes(b"print(1)\r\nprint(2)\r\n")
    assert check_sha(lf) == check_sha(crlf)


def test_tail_keeps_the_start_of_the_cut_line():
    assert runner.tail("DEBUG: x\nok", 9) == "DEBUG: x\nok"  # the cut landed in "DEBUG:" -> "EBUG: x" must not survive
    assert not has_marker(runner.tail("DEBUG: " + "z" * 500 + "\nok", 100), "BUG")
    assert not has_marker(runner.tail("DEBUG: abc\nFIXED: y", 15), "BUG")
    assert runner.tail("short") == "short"
    long_bug = "BUG: " + "x" * 2000  # M3
    assert runner.tail(long_bug) == long_bug[:20] + "..." + long_bug[-runner.TAIL:]
    assert runner.tail("setup\nBUG: " + "y" * 400, 300) == "BUG: " + "y" * 15 + "..." + "y" * 300


def test_long_bug_line_still_counts_as_proof():  # M3
    from fixwatch.extract import decide, last_proof
    log = [{"version": "0.1.18", "rc": 1, "stdout": "BUG: " + "z" * 600, "code": "c"}]
    r = decide(1, "0.1.18", log, "")
    assert last_proof("0.1.18", log) == "c" and len(r.attempts[0]["stdout"]) == 323 and has_marker(r.attempts[0]["stdout"], "BUG")


def test_scrub_removes_home_and_temp_paths(tmp_path):
    from pathlib import Path
    home = str(Path.home())
    text = runner.scrub(f"{tmp_path}/x.py\n{home}/.cache/fixwatch/venvs", str(tmp_path))
    assert str(tmp_path) not in text and home not in text and text.startswith("<tmp>/x.py")


def test_check_with_an_open_file_in_a_temp_dir_and_an_arrow_finishes_on_windows_too(tmp_path, monkeypatch):  # 766
    monkeypatch.setattr(runner, "ensure_env", lambda v: Path(sys.executable))
    s = tmp_path / "c.py"
    s.write_text("import sys, tempfile\nfrom pathlib import Path\nwith tempfile.TemporaryDirectory() as d:\n"
                 "    f = open(Path(d) / 'x.db', 'w')\n    print('FIXED: a \u2192 b', sys.argv == [__file__], __name__)\n    sys.exit(0)\n", encoding="utf-8")
    r = runner.run_once(s, "0.1.27", timeout=30)
    assert classify(r) == "FIXED" and r.stdout_tail.strip() == "FIXED: a \u2192 b True __main__", r.stderr_tail


def test_finished_check_with_orphan_child_keeps_its_output(tmp_path, monkeypatch):  # M1
    monkeypatch.setattr(runner, "ensure_env", lambda v: Path(sys.executable))
    s = tmp_path / "c.py"
    s.write_text("import subprocess, sys\nsubprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
                 "print('BUG: reproduced')\nsys.exit(1)\n")
    r = runner.run_once(s, "0.1.27", timeout=10)
    assert (r.rc, classify(r)) == (1, "BUG") and r.seconds < 10
    slow = tmp_path / "s.py"
    slow.write_text("import time\ntime.sleep(30)\n")
    assert runner.run_once(slow, "0.1.27", timeout=2).rc == 124


def test_install_failure_raises_called_process_error(tmp_path):
    lock = tmp_path / "x.lock"
    lock.touch()
    try:
        runner._run_holding([sys.executable, "-c", "import sys;sys.stderr.write('nope');sys.exit(3)"], lock)
    except subprocess.CalledProcessError as e:
        assert e.returncode == 3 and e.stderr == "nope"
    else:
        raise AssertionError("no error")


def test_report_and_acceptance_leave_out_closed_issues(tmp_path, monkeypatch):  # M6
    row = {"0.1.26": "BUG", "0.1.27": "FIXED", "dev": "FIXED"}
    _results(tmp_path, monkeypatch, {1: row, 2: row}, source="golden")
    text = report.build({1: {"title": "t"}}, {}, "golden")
    assert "#2](" not in text and "still open under awaiting-release: 1.**" in text and "since the run: #2." in text
    acc = report.acceptance({1: {"title": "t"}}, {})
    assert acc.startswith("# Shipped-fix evidence\n\n") and "\n\n1 open" in acc and "#2](" not in acc


def test_acceptance_counts_regressed_then_fixed_like_the_report(tmp_path, monkeypatch):  # L2
    _results(tmp_path, monkeypatch, {1: {"0.1.25": "FIXED", "0.1.26": "BUG", "0.1.27": "FIXED", "dev": "FIXED"}},
             source="golden")
    assert "## First shipped in 0.1.27 (1)" in report.acceptance({1: {}}, {})


def test_tail_keeps_a_long_bug_line_that_ends_in_newline():  # M4
    assert has_marker(runner.tail("BUG: " + "x" * 2000 + "\n"), "BUG")
    assert classify(Run("x", 1, 0, runner.tail("setup\nBUG: " + "x" * 2000 + "\n"), "", "s")) == "BUG"


def test_scrub_removes_repr_form_of_windows_paths():  # M3
    from pathlib import Path
    home = Path.home()
    text = runner.scrub(repr(str(home / "x")) + " " + str(home / "y"), "zz")
    assert str(home) not in text and str(home).replace("\\", "\\\\") not in text and "~" in text
    assert runner.scrub("a/b", "/") == "a/b"  # a root path is not scrubbed into every "/"


def test_check_cwd_holds_no_capture_files(tmp_path, monkeypatch):  # L3
    monkeypatch.setattr(runner, "ensure_env", lambda v: Path(sys.executable))
    s = tmp_path / "c.py"
    s.write_text("import os\nprint('BUG:', os.listdir('.'))\nraise SystemExit(1)\n")
    assert runner.run_once(s, "0.1.27", timeout=30).stdout_tail.strip() == "BUG: []"


def test_verify_compares_fresh_runs_with_the_stored_cells(monkeypatch):
    import pytest
    from fixwatch import matrix
    stored = matrix.load(612, "golden")

    def fresh(change=None, sha=None):
        def run_check(script, v, repeats):
            kind = change or stored["outcome"][v]
            saved = stored["runs"][v][0]["installed_sha256"]
            return [Run(v, int(kind == "BUG"), 0, f"{kind}: x", "", "", sha or saved)]
        return run_check
    seen = []
    monkeypatch.setattr(runner, "run_check", fresh())
    before = (matrix.RESULTS / "golden" / "612.json").read_bytes()
    assert matrix.verify(612, log=seen.append) and [m.split()[1] for m in seen] == ["0.1.24:", "0.1.25:", "0.1.27:"]
    monkeypatch.setattr(runner, "run_check", fresh(change="BUG"))
    assert not matrix.verify(612, log=seen.append)
    monkeypatch.setattr(runner, "run_check", fresh(sha="0" * 64))
    assert not matrix.verify(612, log=seen.append)  # right answer from the wrong wheel
    assert (matrix.RESULTS / "golden" / "612.json").read_bytes() == before
    with pytest.raises(SystemExit):
        matrix.verify(1)
