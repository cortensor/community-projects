"""Reading accuracy against the 30 fixture messages, measured through real agent turns."""

from __future__ import annotations

import json

import pytest

from examples.farmhand.accuracy import measure, render
from examples.farmhand.reading import load_fixtures
from examples.farmhand.standin import reader, task_of
from examples.long_brief.profiles import PROFILES
from outlast.testing.stub_model import StubReply, request_kind

pytestmark = pytest.mark.slow

FIXTURES = load_fixtures()
TEXT = {f["id"]: f["text"] for f in FIXTURES}
ONE_TURN = 9  # requests OpenMinion makes for one turn on this profile before the turn fails


def test_a_reader_that_reads_every_message_right_scores_thirty_of_thirty(stub):
    stub.script = reader(FIXTURES)
    report = measure(PROFILES["stub"])
    assert (report["messages"], report["exact"], report["different"], report["no_answer"]) == (30, 30, 0, 0)
    assert report["by_language"] == {"english": {"messages": 14, "exact": 14}, "pidgin": {"messages": 16, "exact": 16}}
    assert "| 30 | 30 | 0 | 0 |" in render(report)


def test_wrong_readings_are_counted_and_split_by_whether_code_alone_would_stop_them(stub):
    """A price that is not in the message is stopped by grounding. A pen and a count
    swapped are both in the message: only a second reading or the owner can stop that."""
    wrong_price = [{"kind": "sale", "crates": 18, "unit_price": 4800, "paid": True}]
    swapped = [
        {"kind": "collection", "crates": 49, "pen": 1},
        {"kind": "mortality", "pen": 2, "count": 1},
        {"kind": "feed", "bags": 5, "pen": 1},
    ]
    base = reader(FIXTURES, first={TEXT["m26"]: wrong_price, TEXT["m21"]: swapped})

    def script(body: dict) -> StubReply:
        task = task_of(body)
        if request_kind(body) == "entry" and task and task[1] == TEXT["m03"]:
            return StubReply(status=502, content="bad gateway")
        return base(body)

    stub.script = script
    report = measure(PROFILES["stub"], pause=0)
    assert (report["exact"], report["different"], report["no_answer"]) == (27, 2, 1)
    assert (report["stopped_by_code"], report["not_stopped_by_code"]) == (1, 1)
    rows = {row["id"]: row for row in report["rows"]}
    assert rows["m26"]["outcome"] == "different" and rows["m26"]["stopped_by_code"] is True
    assert rows["m26"]["ungrounded"] == ["sale unit_price 4800 is not in the message"]
    assert rows["m21"]["outcome"] == "different" and rows["m21"]["stopped_by_code"] is False
    assert rows["m03"]["outcome"] == "no_answer" and rows["m03"]["error_type"] == "ProviderError"
    assert rows["m03"]["tries"] == 4 and rows["m01"]["tries"] == 1


def test_readings_written_as_openminions_respond_arguments_are_measured_as_readings(stub):
    """Otherwise the page would measure how OpenMinion hands the reply back, not how the
    model reads: the envelope validates as a reading with no events."""
    base = reader(FIXTURES)

    def script(body: dict) -> StubReply:
        reply = base(body)
        if request_kind(body) != "entry" or not reply.content:
            return reply
        return StubReply(content=json.dumps({"answer": reply.content, "freshness": "local_only"}))

    stub.script = script
    report = measure(PROFILES["stub"], limit=4)
    assert (report["messages"], report["exact"], report["different"], report["no_answer"]) == (4, 4, 0, 0)
    assert all(row["tries"] == 1 for row in report["rows"])


def test_rows_are_saved_as_they_are_measured_and_a_second_run_reads_only_the_rest(stub, tmp_path):
    """A live run of 30 messages takes hours. One that is stopped keeps what it measured."""
    stub.script = reader(FIXTURES)
    saved = tmp_path / "rows.jsonl"
    measure(PROFILES["stub"], limit=2, rows_path=saved)
    assert [json.loads(line)["id"] for line in saved.read_text().splitlines()] == ["m01", "m02"]
    saved.write_text(saved.read_text() + '{"id": "m03", "outcome": "exa')  # a line torn by a kill
    asked_before = sum(request_kind(body) == "entry" for body in stub.requests)

    report = measure(PROFILES["stub"], limit=4, rows_path=saved)
    assert sum(request_kind(body) == "entry" for body in stub.requests) - asked_before == 2  # m03 and m04 only
    assert [row["id"] for row in report["rows"]] == ["m01", "m02", "m03", "m04"] and report["exact"] == 4
    assert [json.loads(line)["id"] for line in saved.read_text().splitlines()] == ["m01", "m02", "m03", "m04"]


def test_a_message_that_got_no_answer_is_read_again_by_a_later_run(stub, tmp_path):
    """The first live run met an outage: every try for a message timed out, and the saved row
    said "no answer" for good. A later run of the same command now reads those again, and
    only those, so that a provider's bad hour is not scored as the reader's."""
    base = reader(FIXTURES)
    down = [True]

    def script(body: dict) -> StubReply:
        task = task_of(body)
        if down[0] and request_kind(body) == "entry" and task and task[1] == TEXT["m02"]:
            return StubReply(status=502, content="bad gateway")
        return base(body)

    stub.script = script
    saved = tmp_path / "rows.jsonl"
    first = measure(PROFILES["stub"], limit=3, tries=1, pause=0, rows_path=saved)
    assert [row["outcome"] for row in first["rows"]] == ["exact", "no_answer", "exact"]

    down[0] = False
    asked_before = sum(request_kind(body) == "entry" for body in stub.requests)
    second = measure(PROFILES["stub"], limit=3, tries=1, pause=0, rows_path=saved)
    assert sum(request_kind(body) == "entry" for body in stub.requests) - asked_before == 1  # m02 only
    assert [row["outcome"] for row in second["rows"]] == ["exact", "exact", "exact"]
    again = second["rows"][1]
    assert (again["id"], again["tries"], again["earlier_tries"]) == ("m02", 2, 1)
    assert (second["no_answer"], second["read_again"]) == (0, 1)
    assert [json.loads(line)["id"] for line in saved.read_text().splitlines()] == ["m01", "m02", "m03", "m02"]


def test_the_number_of_tries_can_be_set_on_the_command_line(monkeypatch, tmp_path, capsys):
    """An outage needs more patience than four tries; the run says how many it was given."""
    import examples.farmhand.__main__ as cli

    seen = {}

    def measure_live(profile, out, *, limit=None, upstream=None, quota=None, tries=4):
        out.mkdir(parents=True, exist_ok=True)  # as the real one does
        seen.update(tries=tries, limit=limit)
        return {"provider": profile.name, "label": profile.label, "model": profile.model, "messages": 0,
                "exact": 0, "different": 0, "no_answer": 0, "read_again": 0, "stopped_by_code": 0,
                "not_stopped_by_code": 0, "by_language": {}, "quota_wait_seconds": 0.0, "rows": []}

    monkeypatch.setattr(cli, "measure_live", measure_live)
    monkeypatch.setenv("CORTENSOR_API_KEY", "sk-not-a-real-key-0123456789abcdef")
    assert cli.main(["accuracy", "--provider", "portal", "--tries", "9", "--limit", "2",
                     "--out", str(tmp_path / "out"), "--quota-dir", str(tmp_path / "quota")]) == 0
    assert seen == {"tries": 9, "limit": 2}


def test_a_limit_reads_only_the_first_messages(stub):
    stub.script = reader(FIXTURES)
    report = measure(PROFILES["stub"], limit=3)
    assert report["messages"] == 3 and [row["id"] for row in report["rows"]] == ["m01", "m02", "m03"]


def test_a_message_whose_turn_fails_is_read_again(stub):
    """On a provider that fails half its requests, one try each would leave half the
    messages with no reading, and the page would measure the provider, not the reader."""
    base = reader(FIXTURES)
    failed: list[int] = []

    def script(body: dict) -> StubReply:
        task = task_of(body)
        if request_kind(body) == "entry" and task and task[1] == TEXT["m02"] and len(failed) < ONE_TURN:
            failed.append(1)
            return StubReply(status=502, content="bad gateway")
        return base(body)

    stub.script = script
    report = measure(PROFILES["stub"], limit=3, pause=0)
    assert (report["exact"], report["no_answer"], report["read_again"]) == (3, 0, 1)
    assert [row["tries"] for row in report["rows"]] == [1, 2, 1]
    assert "1 needed more than one try" in render(report)


def test_a_key_the_provider_repeats_is_not_written_to_the_record(stub, monkeypatch):
    key = "gsk_FAKEKEY0123456789abcdefXYZ"
    monkeypatch.setenv("GROQ_API_KEY", key)
    stub.script = lambda body: StubReply(status=401, content=f"Incorrect API key provided: {key}")
    report = measure(PROFILES["stub"], limit=1, tries=1)
    row = report["rows"][0]
    assert row["outcome"] == "no_answer" and "Incorrect API key provided: ***" in row["error"]
    assert key not in str(report)


def test_waiting_for_the_providers_allowance_happens_before_every_try_and_is_not_timed(stub):
    import time

    base = reader(FIXTURES)
    failed: list[int] = []
    asked: list[int] = []

    def script(body: dict) -> StubReply:
        task = task_of(body)
        if request_kind(body) == "entry" and task and task[1] == TEXT["m02"] and len(failed) < ONE_TURN:
            failed.append(1)
            return StubReply(status=502, content="bad gateway")
        return base(body)

    def before_turn() -> None:
        asked.append(1)
        time.sleep(0.5)  # as if waiting for room in the allowance

    stub.script = script
    began = time.monotonic()
    report = measure(PROFILES["stub"], limit=3, pause=0, before_turn=before_turn)
    took = time.monotonic() - began
    assert [row["tries"] for row in report["rows"]] == [1, 2, 1] and len(asked) == 4
    assert report["quota_wait_seconds"] == pytest.approx(2.0, abs=0.3)
    assert sum(row["seconds"] for row in report["rows"]) == pytest.approx(took - 2.0, abs=0.5)
    assert "The run waited 2 seconds for room in the provider's request allowance" in render(report)
    assert "allowance" not in render(measure(PROFILES["stub"], limit=1))  # nothing to say when nothing waited


def test_a_live_measurement_goes_through_the_relay_and_keeps_to_the_allowance(stub, tmp_path, monkeypatch):
    """The live path, with the stub in the provider's place and a made-up key."""
    import json

    from examples.farmhand.__main__ import measure_live
    from outlast.testing.quota import Quota

    class Moved:
        at = 3_000_000.0

        def now(self) -> float:
            return self.at

        def sleep(self, seconds: float) -> None:
            self.at += seconds

    key = "pk-FAKEKEY0123456789abcdef"
    monkeypatch.setenv("CORTENSOR_API_KEY", key)
    stub.script = reader(FIXTURES)
    moved = Moved()
    quota = Quota(tmp_path / "allowance.log", ((5, 7200.0),), now=moved.now, sleep=moved.sleep)
    out = tmp_path / "accuracy"
    report = measure_live(PROFILES["portal"], out, limit=3, upstream=stub.url, quota=quota)
    assert (report["messages"], report["exact"]) == (3, 3)
    requests = [json.loads(line) for line in (out / "relay.jsonl").read_text().splitlines()]
    sent = [line for line in (tmp_path / "allowance.log").read_text().splitlines() if line.startswith("r ")]
    assert len(requests) == len(sent) >= 3 and all(request["status"] == 200 for request in requests)
    assert quota.waited > 0  # three readings do not fit in five requests: it waited for room
    for path in out.rglob("*"):
        if path.is_file():
            assert key.encode() not in path.read_bytes(), path
    # The rows are kept in the folder: the same command goes on where a stopped run was.
    assert [json.loads(line)["id"] for line in (out / "rows.jsonl").read_text().splitlines()] == ["m01", "m02", "m03"]
    again = measure_live(PROFILES["portal"], out, limit=3, upstream=stub.url, quota=quota)
    assert again["exact"] == 3
    assert len((out / "relay.jsonl").read_text().splitlines()) == len(requests)  # nothing was asked again
