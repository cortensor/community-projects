"""The runner's own safety: a run during which the host slept is void and is repeated, a run
never lands on top of an older one, and a control run has no faults."""

from __future__ import annotations

import inspect
import json

import pytest
from openminion.modules.a2a.runtime import A2ARuntime

from outlast.chaos import runner
from outlast.chaos.__main__ import main, parse
from outlast.chaos.faults import build_schedule
from outlast.chaos.runner import ClockWatch, HostClockJumped, run_arm, run_one


class Hands:
    """A wall clock and an uptime clock a test can move apart."""

    def __init__(self) -> None:
        self.wall_now, self.uptime_now = 1_000.0, 50.0

    def wall(self) -> float:
        return self.wall_now

    def uptime(self) -> float:
        return self.uptime_now


def test_clock_watch_is_quiet_while_wall_time_and_uptime_move_together():
    hands = Hands()
    watch = ClockWatch(wall=hands.wall, uptime=hands.uptime)
    hands.wall_now += 800.0
    hands.uptime_now += 800.2
    watch.check()
    assert watch.drift() == pytest.approx(-0.2)


def test_clock_watch_notices_the_machine_slept():
    hands = Hands()
    watch = ClockWatch(wall=hands.wall, uptime=hands.uptime)
    hands.wall_now += 2_700.0   # 45 minutes passed on the wall
    hands.uptime_now += 276.0   # the machine was awake for under five of them
    with pytest.raises(HostClockJumped, match=r"\+2424\.0 s"):
        watch.check()


def test_run_arm_refuses_a_directory_that_already_holds_a_run(tmp_path):
    (tmp_path / "outlast").mkdir()
    (tmp_path / "outlast" / "jobs.db").write_text("an older run")
    with pytest.raises(FileExistsError, match="already holds a run"):
        run_arm("outlast", build_schedule(1, jobs=2, duration=600.0), tmp_path)
    assert (tmp_path / "outlast" / "jobs.db").read_text() == "an older run"


def fake_run_arm(outcomes: list):
    def run(arm, schedule, out_dir, **options):
        directory = out_dir / arm
        directory.mkdir(parents=True)
        (directory / "jobs.db").write_text("files of this attempt")
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        (directory / "result.json").write_text(json.dumps(outcome))
        return dict(outcome, events=len(schedule.events))
    return run


def test_run_one_repeats_a_run_voided_by_a_clock_jump(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "run_arm", fake_run_arm([HostClockJumped("moved +900.0 s"), {"arm": "outlast"}]))
    result = run_one("outlast", 3, jobs=5, duration=7200.0, out_dir=str(tmp_path))
    assert result["voided_attempts"] == ["moved +900.0 s"] and result["events"] > 0
    assert (tmp_path / "seed-3" / "outlast.void-1" / "jobs.db").exists()  # kept aside, not deleted
    assert json.loads((tmp_path / "seed-3" / "outlast" / "result.json").read_text())["voided_attempts"] == [
        "moved +900.0 s"]


def test_run_one_gives_up_after_three_voided_attempts(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "run_arm", fake_run_arm([HostClockJumped(f"jump {n}") for n in (1, 2, 3)]))
    with pytest.raises(HostClockJumped, match="3 attempts in a row"):
        run_one("outlast", 3, jobs=5, duration=7200.0, out_dir=str(tmp_path))
    assert sorted(p.name for p in (tmp_path / "seed-3").iterdir()) == ["outlast.void-1", "outlast.void-2",
                                                                       "outlast.void-3"]


def test_a_control_run_has_the_same_jobs_and_no_faults(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "run_arm", fake_run_arm([{"arm": "outlast"}]))
    assert run_one("outlast", 3, jobs=5, duration=7200.0, out_dir=str(tmp_path), faults=False)["events"] == 0


def test_the_command_line_refuses_a_folder_that_is_not_empty(tmp_path, capsys):
    (tmp_path / "report.md").write_text("an earlier report")
    assert main(["--jobs", "1", "--seeds", "1", "--out", str(tmp_path)]) == 2
    assert "is not empty" in capsys.readouterr().err
    assert (tmp_path / "report.md").read_text() == "an earlier report"


def test_at_the_default_speed_the_stock_stale_limit_is_the_one_openminion_ships_with():
    """OpenMinion's A2A layer keeps real time and takes its stale-heartbeat limit in whole
    seconds, never less than one. The benchmark gives it one real second, so the clock speed
    decides what that is in simulated time. By default it must come to OpenMinion's own
    default, or the stock arms are judged under a limit nobody runs them with."""
    shipped = inspect.signature(A2ARuntime.__init__).parameters["recovery_stale_heartbeat_sec"].default
    one_real_second = inspect.signature(run_arm).parameters["stale"].default
    assert one_real_second == 1
    assert parse([]).clock_speed * one_real_second == shipped
    assert inspect.signature(run_arm).parameters["speed"].default * one_real_second == shipped
