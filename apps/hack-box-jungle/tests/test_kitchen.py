import subprocess
import threading

from check_audit.engine import Report
from check_audit.kitchen import Remote, _fitting, serve
from check_audit.models import CheckResult, Finding, Review, ReviewedFinding

from check_audit.scanners import clean_leftovers


class Door:
    """Plays the public door: one project in line, and it writes down what it hears."""

    def __init__(self, stop, kept=True):
        self.stop, self.kept, self.heard, self.left = stop, kept, [], [
            {"id": "job-from-the-door", "name": "owner/project", "goals": ["gitleaks.other"], "private": True, "token": "t0ken"}
        ]

    def say(self, what, **fields):
        self.heard.append((what, fields))
        if what == "next" and not self.left:
            self.stop.set()
        return self.left.pop() if what == "next" and self.left else {"kept": self.kept}

    insist = say


def run(tmp_path, kept, joined):
    stop, tokens, used = threading.Event(), {}, []
    door = Door(stop, kept)
    finding = Finding(id="", tool="T", rule="r", title="t", file="a.py", line=1, tool_severity="low", evidence="a private log")
    item = ReviewedFinding(finding=finding, review=Review(verdict="unreviewed", severity="low", reason="", reviewed_by="T"))

    def work(job, source, progress):
        used.append((source, tokens.get(job.id)))
        return Report([CheckResult(check="code", outcome="review", summary="", items=[item])], joined=joined)

    line = Remote(door, work, tmp_path, None)
    serve(door, line, tokens, stop)
    return door, line, tokens, used


def test_the_report_goes_to_the_door_and_nothing_stays_here(tmp_path):
    door, line, tokens, used = run(tmp_path, kept=True, joined=True)
    said = next(fields for what, fields in door.heard if what == "done")
    assert said["id"] == "job-from-the-door" and said["state"] == "done" and "# Hack Box Jungle" in said["report"]
    assert "a private log" not in str(door.heard)
    assert used == [("https://github.com/owner/project", "t0ken")] and tokens == {}
    assert list(tmp_path.glob("*.json")) == [] and line.waiting() == 0


def test_a_report_deleted_by_its_owner_is_forgotten(tmp_path):
    _, line, _, _ = run(tmp_path, kept=False, joined=False)
    assert list(tmp_path.glob("*.json")) == [] and line.get("job-from-the-door") is None


def test_a_report_that_the_ai_has_not_finished_stays_until_then(tmp_path):
    run(tmp_path, kept=True, joined=False)
    assert len(list(tmp_path.glob("*.json"))) == 1


def test_code_left_by_a_power_cut_is_deleted_at_the_next_start(tmp_path, monkeypatch):
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr("check_audit.scanners.run_capped", lambda *a, **k: subprocess.CompletedProcess(a, 0, "", ""))
    for name in ("jungle-ab12cd_9", "jungle-npm-ab12cd_9", "jungle-of-someone-else"):
        (tmp_path / name / "project").mkdir(parents=True)
        (tmp_path / name / "project" / "secret.py").write_text("x")
    clean_leftovers()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["jungle-of-someone-else", "jungle.lock"]


def test_a_second_program_on_this_computer_does_not_clean(tmp_path, monkeypatch):
    """check-web started while check-kitchen works must not delete the project in its hands."""

    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr("check_audit.scanners.run_capped", lambda *a, **k: subprocess.CompletedProcess(a, 0, "", ""))
    clean_leftovers()  # the first one holds the lock
    (tmp_path / "jungle-ab12cd_9").mkdir()
    clean_leftovers()
    assert (tmp_path / "jungle-ab12cd_9").is_dir()


def test_the_lock_is_never_followed_to_another_file(tmp_path, monkeypatch):
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr("check_audit.scanners.run_capped", lambda *a, **k: subprocess.CompletedProcess(a, 0, "", ""))
    (tmp_path / "diary.txt").write_text("mine")
    (tmp_path / "jungle.lock").symlink_to(tmp_path / "diary.txt")
    (tmp_path / "jungle-ab12cd_9").mkdir()
    clean_leftovers()
    assert (tmp_path / "diary.txt").read_text() == "mine" and (tmp_path / "jungle-ab12cd_9").is_dir()


def test_thousands_of_warnings_are_cut_and_the_worst_stay():
    def item(n):
        return ReviewedFinding(
            finding=Finding(id="", tool="T", rule="r", title=f"{n} " + "x" * 390, file="a.py", line=n, tool_severity="low"),
            review=Review(verdict="unreviewed", severity="low", reason="", reviewed_by="T"),
        )

    kept = _fitting([CheckResult(check="code", outcome="fail", summary="", items=[item(n) for n in range(5000)])])
    assert kept[0].items[0].finding.line == 0 and 50 < len(kept[0].items) <= 200
