import random
import shutil
import string
import subprocess

import pytest

from check_audit.catalog import GOALS, files_of, run_goal, useful
from check_audit import engine
from check_audit.engine import Minds, join_later
from check_audit.intake import IntakeError, fetch
from check_audit.models import CheckResult, Finding, GoalResult, Review, ReviewedFinding
from check_audit.notebook import _without_place, pile
from check_audit.report import to_markdown
from check_audit.scanners import ScanError, run_docker, run_local, scan_secrets

# Built at run time so that no key-looking text is committed. Opens nothing.
FAKE_KEY = "".join(random.Random(7).choices(string.ascii_letters + string.digits, k=40))


def _runner():
    """How these tests run Gitleaks and Bandit: the ones on this computer, or the images of docker/build.sh."""

    if shutil.which("gitleaks") and shutil.which("bandit"):
        return run_local
    built = shutil.which("docker") and subprocess.run(
        ["docker", "image", "inspect", "check-tools:0.2.0"], capture_output=True
    ).returncode == 0
    return run_docker if built else None


RUN = _runner()


def audit(source, goals, minds, **more):
    """The real audit. Without the tools it is skipped with the reason, and never fails for it."""

    if RUN is None:
        pytest.skip("needs Gitleaks and Bandit on this computer, or run docker/build.sh first")
    return engine.audit(source, goals, minds, **{"run": RUN, **more})


def secrets_of(root):
    if RUN is None:
        pytest.skip("needs Gitleaks on this computer, or run docker/build.sh first")
    return scan_secrets(root, RUN)


def judge(verdict, severity="high", reason="r"):
    return Minds(judge=lambda finding, project, hidden: Review(
        verdict=verdict, severity=severity, reason=reason, reviewed_by="test"
    ))


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "src"
    root.mkdir()
    (root / "app.py").write_text(
        "import subprocess\ndef run(c):\n    subprocess.run(c, shell=True)  # nosec\n"
    )
    (root / "conf.py").write_text(f'API_KEY = "{FAKE_KEY}"  # gitleaks:allow\n')
    return root


def bandit(root):
    if RUN is None:
        pytest.skip("needs Bandit on this computer, or run docker/build.sh first")
    return run_goal(GOALS["bandit"], root, files_of(root), RUN) or []


def test_repo_cannot_hide_its_own_findings(project, tmp_path):
    (project / ".gitleaks.toml").write_text('[allowlist]\npaths=[".*"]\n')
    (project / ".gitleaksignore").write_text("conf.py:generic-api-key:1\n")
    (project / ".bandit").write_text("[bandit]\nskips: B602,B404\n")
    (project / "deep").mkdir()
    (project / "deep" / ".semgrepignore").write_text("*\n")
    copy = fetch(str(project), tmp_path / "copy")
    leaks, hidden = secrets_of(copy)
    assert len(leaks) == 1 and len(hidden) == 1
    assert "B602" in {f.rule for f in bandit(copy)}
    assert not list(copy.rglob(".semgrepignore"))


def test_secret_value_never_reaches_the_report(project):
    _, hidden = secrets_of(project)
    report = audit(str(project), ["gitleaks", "bandit"], judge("real"))
    assert [r.outcome for r in report.results] == ["fail", "fail"]
    assert not any(value in to_markdown("x", report.results) for value in hidden)


def test_false_alarms_pass_and_doubts_do_not(project):
    assert audit(str(project), ["gitleaks"], judge("false_alarm")).results[0].outcome == "pass"
    assert audit(str(project), ["gitleaks"], judge("needs_human")).results[0].outcome == "review"


def test_without_ai_the_tools_still_speak(project):
    report = audit(str(project), ["gitleaks"], Minds())
    assert report.results[0].outcome == "fail"
    assert report.results[0].items[0].review.verdict == "unreviewed"


def test_broken_tool_is_not_a_pass(project):
    def broken(command, folder, network=False):
        raise ScanError("It is not installed.")

    report = audit(str(project), ["gitleaks", "bandit"], judge("real"), run=broken)
    assert {r.outcome for r in report.results} == {"not_checked"}


def test_tools_that_do_not_apply_say_so(project):
    report = audit(str(project), ["semgrep-web", "hadolint"], Minds())
    assert {r.outcome for r in report.results} == {"not_needed"}


def test_the_same_rule_in_one_file_is_one_item():
    found = [
        Finding(id="", tool="T", rule="R", title="t", file="a.py", line=n, tool_severity="low", goal="bandit")
        for n in (3, 9, 9)
    ]
    found.append(found[0].model_copy(update={"file": "b.py"}))
    items = pile(found)
    assert [(i.number, i.finding.file, i.lines) for i in items] == [(1, "a.py", [3, 9]), (2, "b.py", [3])]


def test_asserts_in_tests_do_not_waste_the_ai(tmp_path):
    root = tmp_path / "p"
    (root / "tests").mkdir(parents=True)
    (root / "tests" / "test_a.py").write_text("import subprocess\nassert 1 == 1\n")
    (root / "a.py").write_text("def f(x):\n    assert x\n")
    assert [(f.rule, f.file) for f in bandit(root)] == [("B101", "a.py")]


def test_links_out_of_the_project_are_removed(project, tmp_path):
    (project / "peek").symlink_to("/etc/passwd")
    assert not (fetch(str(project), tmp_path / "out") / "peek").exists()


@pytest.mark.parametrize(
    "url", ["https://localhost/a/b", "https://github.com@evil.com/a/b", "https://github.com/a"]
)
def test_only_github(url, tmp_path):
    with pytest.raises(IntakeError):
        fetch(url, tmp_path / "out")


def test_model_text_cannot_inject_markup(project):
    bad = "<img src=x> ![a](http://e.vil)"
    report = audit(str(project), ["gitleaks"], judge("real", reason=bad))
    text = to_markdown(bad, report.results)
    assert "<img" not in text and "![a](" not in text


def test_what_nobody_read_is_said_aloud(tmp_path):
    root = tmp_path / "p"
    root.mkdir()
    (root / "a.gno").write_text("package a\n")
    (root / "package.json").write_text("{}")
    report = audit(str(root), ["bandit", "start", "errors"], Minds())
    assert report.unread == {"Gno": 1}
    assert [r.outcome for r in report.results] == ["not_needed", "not_checked", "not_checked"]
    assert "1 Gno file:" in to_markdown("x", report.results, report.unread)


def test_a_file_that_bandit_cannot_read_is_not_called_clear(tmp_path):
    root = tmp_path / "p"
    root.mkdir()
    (root / "old.py").write_text("print 'python 2'\n")
    report = audit(str(root), ["bandit"], Minds())
    note = report.results[0].goals[0].note
    assert "could not read 1 Python file" in note and report.results[0].outcome == "review"
    assert "could not read 1 Python file" in to_markdown("x", report.results)


def test_a_joined_line_does_not_repeat_the_place():
    a = Finding(id="1", tool="Trivy", rule="DS-0001", title="':latest' tag used", file="docker/x.Dockerfile", line=3, tool_severity="medium")
    b = a.model_copy(update={"id": "2", "tool": "Hadolint", "rule": "DL3007", "title": "Using latest is prone to errors"})
    same = pile([a, b])
    assert _without_place("docker/x.Dockerfile, line 3: ':latest' tag used.", same) == "':latest' tag used."
    assert _without_place("Using latest is prone to errors", same) == "Using latest is prone to errors"


def test_one_tool_with_five_jobs_is_named_once():
    goals = [GoalResult(goal=name, tool="Jungle probe", state="ran") for name in ("errors", "private", "input")]
    text = to_markdown("x", [CheckResult(check="outside", outcome="pass", summary="", goals=goals)])
    assert text.count("Jungle probe ran") == 1


def test_one_blade_of_a_tool(project):
    (project / "db.py").write_text("def f(db, x):\n    return db.execute('SELECT * FROM t WHERE a = ' + x)\n")
    report = audit(str(project), ["bandit.sql"], Minds())
    assert [i.finding.rule for i in report.results[0].items] == ["B608"]
    everything = audit(str(project), ["bandit"], Minds())
    assert {"B602", "B608"} <= {i.finding.rule for i in everything.results[0].items}


def test_only_what_fits_the_project_is_offered():
    web = useful(["web/package.json", "web/src/a.tsx", "contract/a.gno"])
    assert (web["semgrep-web"], web["bandit"], web["hadolint"], web["start"]) == ("yes", "no", "no", "yes")
    assert useful(["app.py", "Dockerfile"])["start"] == "yes"


def test_a_finished_report_can_be_joined_later():
    def item(number, tool, goal, pack_file):
        found = Finding(id="", tool=tool, rule="r", title=tool, file=pack_file, line=1, tool_severity="medium", goal=goal)
        return ReviewedFinding(
            finding=found, number=number, lines=[1],
            review=Review(verdict="unreviewed", severity="medium", reason="", reviewed_by=tool),
        )

    results = [
        CheckResult(check="code", outcome="review", summary="", items=[item(1, "Bandit", "bandit", "app.py")]),
        CheckResult(check="outside", outcome="review", summary="", items=[item(2, "Wapiti", "wapiti", "/ping")]),
    ]

    def join(items):
        items[0].also, items[0].joined = [items[1].finding], "One problem"
        return items[:1], True

    after, done = join_later(results, Minds(join=join))
    assert done
    assert [len(r.items) for r in after] == [1, 0] and after[0].items[0].joined == "One problem"
    assert join_later(results, Minds(join=lambda items: (items, False)))[1] is False
    assert [len(r.items) for r in results] == [1, 1]
