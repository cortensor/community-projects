"""A provider's request allowance, kept in a file that every run against the account shares."""

from __future__ import annotations

import pytest

from outlast.testing.quota import Quota, QuotaSpent, waited_words


class Time:
    """A clock the test moves; sleeping moves it too."""

    def __init__(self, at: float = 1_000_000.0) -> None:
        self.at = at
        self.slept: list[float] = []

    def now(self) -> float:
        return self.at

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.at += seconds


def make(tmp_path, time, limits=((3, 100.0),), **more) -> Quota:
    return Quota(tmp_path / "quota" / "provider.log", limits, now=time.now, sleep=time.sleep, **more)


def test_there_is_room_until_the_window_is_full(tmp_path):
    time = Time()
    quota = make(tmp_path, time)
    assert quota.wait_seconds(3) == 0
    quota.note()
    quota.note()
    assert quota.wait_seconds(1) == 0
    assert quota.wait_seconds(2) > 0
    assert quota.used(100.0) == 2


def test_room_comes_back_as_the_oldest_requests_leave_the_window(tmp_path):
    time = Time()
    quota = make(tmp_path, time)
    for seconds in (0, 10, 20):  # sent at +0, +10 and +20
        time.at = 1_000_000.0 + seconds
        quota.note()
    time.at = 1_000_030.0
    assert quota.wait_seconds(1) == pytest.approx(70.0)   # the one sent at +0 leaves at +100
    assert quota.wait_seconds(2) == pytest.approx(80.0)   # and the one sent at +10 at +110
    assert quota.wait_seconds(3) == pytest.approx(90.0)


def test_waiting_sleeps_until_the_requests_fit_and_says_how_long(tmp_path):
    time = Time()
    quota = make(tmp_path, time)
    for _ in range(3):
        quota.note()
    assert quota.wait(1) == pytest.approx(100.0, abs=1.0)
    assert quota.wait(1) == 0 and quota.waited == pytest.approx(100.0, abs=1.0)
    assert max(time.slept) <= 30.0  # in short naps: a hold or another run's requests are seen in time


def test_every_window_must_have_room(tmp_path):
    time = Time()
    quota = make(tmp_path, time, limits=((2, 100.0), (3, 1000.0)))
    for _ in range(2):
        quota.note()
    time.at += 150  # the short window is empty again
    assert quota.wait_seconds(1) == 0
    quota.note()
    time.at += 150
    assert quota.wait_seconds(1) == pytest.approx(700.0)  # three in the long window until +1000


def test_two_runs_share_one_record(tmp_path):
    time = Time()
    one, other = make(tmp_path, time), make(tmp_path, time)
    one.note()
    other.note()
    one.note()
    assert other.used(100.0) == 3 and other.wait_seconds(1) > 0


def test_a_hold_from_the_provider_stops_everything_until_it_ends(tmp_path):
    time = Time()
    quota = make(tmp_path, time)
    quota.hold(240.0)
    assert make(tmp_path, time).wait_seconds(1) == pytest.approx(240.0)
    time.at += 250
    assert quota.wait_seconds(1) == 0


def test_more_than_the_allowance_can_never_fit(tmp_path):
    with pytest.raises(ValueError, match="4 requests can never fit in an allowance of 3"):
        make(tmp_path, Time()).wait_seconds(4)


def test_a_wait_longer_than_the_patience_is_refused_not_slept(tmp_path):
    time = Time()
    quota = make(tmp_path, time, limits=((1, 7 * 86400.0),))
    quota.note()
    with pytest.raises(QuotaSpent) as spent:
        quota.wait(1, patience=3 * 3600.0)
    assert spent.value.seconds == pytest.approx(7 * 86400.0) and time.slept == []


def test_old_and_torn_lines_are_passed_over(tmp_path):
    time = Time()
    quota = make(tmp_path, time)
    quota.note()
    with quota.path.open("a") as log:
        log.write("r not-a-number\nsomething else\nr 12")  # a line a killed process left half written
    time.at += 50
    assert make(tmp_path, time).used(100.0) == 1


def test_it_reads_as_words(tmp_path):
    quota = make(tmp_path, Time(), limits=((95, 7200.0), (950, 604800.0)))
    assert quota.words() == "95 requests in any 2 hours and 950 in any 7 days"


@pytest.mark.parametrize(
    ("seconds", "words"),
    [(0.4, "1 second"), (2.0, "2 seconds"), (59.4, "59 seconds"), (60.0, "1 minute"), (150.0, "2 minutes"),
     (3599.0, "60 minutes"), (3600.0, "1.0 hours"), (7200.0, "2.0 hours"), (9000.0, "2.5 hours")],
)
def test_a_wait_is_said_in_the_unit_a_reader_would_use(seconds, words):
    assert waited_words(seconds) == words
