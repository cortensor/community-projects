"""When the demo gives up waiting, it has to say what each part was doing: a judge who
sees only "timed out" cannot tell a slow machine from a broken service."""

from __future__ import annotations

import pytest

from examples.farmhand import demo
from examples.farmhand.office import METHOD
from outlast.outbox import Outbox
from outlast.store import JobStore


class Office:
    """Stands where the office child process would be."""

    pid = 4242

    def __init__(self, lines: list[str], running: bool = True, exit_code: int | None = None) -> None:
        self.lines, self.running, self.exit_code = lines, running, exit_code

    def alive(self) -> bool:
        return self.running

    def output(self) -> str:
        return "\n".join(self.lines)


@pytest.fixture
def waiting(tmp_path):
    made = demo.Demo(tmp_path, quiet=True)
    made.store = JobStore(tmp_path / "office.db")
    made.box = Outbox(tmp_path / "field.db", sender="field")
    made.office = Office(["port 1", "Traceback: the office printed this"])
    yield made
    made.store.close()
    made.box.close()


def test_a_wait_that_times_out_says_what_each_part_was_doing(waiting):
    waiting.box.submit("tg:11:1", METHOD, {"text": "Pen 1: 2 birds dead", "day": demo.DAY, "reporter": "Ada"})
    waiting.sent["tg:11:1"] = ("Ada", "m02")
    waiting.store.accept("tg:12:1", "field", METHOD, {"text": "3 fowl die for pen 2", "day": demo.DAY})
    waiting.requests.update(sent=6, failed=4)

    with pytest.raises(TimeoutError) as raised:
        waiting.wait("something that never comes", lambda: False, timeout=0.2)

    told = str(raised.value)
    assert told.startswith("the demo waited 0s for something that never comes")
    assert "office process 4242: running" in told
    assert "Traceback: the office printed this" in told  # what the office itself printed
    assert "tg:11:1" in told and "QUEUED" in told  # the report the field service still holds
    assert "tg:12:1" in told and "ACCEPTED" in told  # the job the office holds
    assert "6 requests, 4 failed" in told  # what the stand-in model saw


def test_the_account_says_so_when_the_office_process_has_died(waiting):
    waiting.office = Office(["port 1"], running=False, exit_code=-10)
    assert "office process 4242: not running (ended by signal 10)" in waiting.state_of_things()
    waiting.office = Office(["port 1"], running=False, exit_code=3)
    assert "office process 4242: not running (exit code 3)" in waiting.state_of_things()


def test_the_account_starts_at_the_fatal_error_when_the_office_left_one(waiting):
    crash = ["Fatal Python error: Bus error", "", "Current thread 0x1 (most recent call first):",
             '  File "runner.py", line 522 in _update_sqlite_metadata_after_migration']
    waiting.office = Office(["port 1", *crash, *[f"  File \"other.py\", line {n} in later" for n in range(90)]],
                            running=False, exit_code=-10)
    told = waiting.state_of_things()
    assert "office said: Fatal Python error: Bus error" in told
    assert "line 522 in _update_sqlite_metadata_after_migration" in told
    assert "line 89 in later" not in told  # the end of a long dump is not what explains it


def test_the_office_is_started_so_that_a_native_crash_leaves_a_python_traceback(waiting, monkeypatch):
    started = {}

    def spawn(args, env=None, **_):
        started["args"] = args
        return Office(["port 1"])

    monkeypatch.setattr(demo.procs, "spawn", spawn)
    waiting.port, waiting.env, waiting.token = 1, {}, "t"
    waiting.start_office()
    assert started["args"][1:3] == ["-X", "faulthandler"]


def test_the_demo_command_ends_with_the_account_and_exit_code_1_not_a_traceback(monkeypatch, capsys, tmp_path):
    from examples.farmhand import __main__ as command

    def gives_up(out, **_):
        raise TimeoutError("the demo waited 120s for a first reading to be saved\noffice process 1: running")

    monkeypatch.setattr(demo, "run", gives_up)
    assert command.main(["demo", "--out", str(tmp_path)]) == 1
    printed = capsys.readouterr().err
    assert "the demo waited 120s for a first reading to be saved" in printed and "office process 1: running" in printed
