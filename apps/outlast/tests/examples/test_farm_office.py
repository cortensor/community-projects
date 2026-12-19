"""The farm ledger workflow, with real OpenMinion agent turns against the stub model."""

from __future__ import annotations

import json
import re

import pytest

from examples.farmhand import ledger
from examples.farmhand.office import METHOD, READER, SECOND_READER, STEPS, message_for, register
from examples.farmhand.reading import FIELDS, KINDS, load_fixtures
from examples.farmhand.standin import reader, task_of
from outlast.testing.stub_model import StubReply, request_kind
from tests.unit.helpers import Bench

pytestmark = pytest.mark.slow  # real agent turns

DAY = "2026-12-18"
FIXTURES = load_fixtures()
TEXT = {f["id"]: f["text"] for f in FIXTURES}
ENDED = ("DONE", "DEAD", "REJECTED", "WAITING_APPROVAL")


@pytest.fixture
def bench(tmp_path):
    b = Bench(tmp_path)
    ledger.set_up(b.store.connection())
    yield b
    b.close()


def run_job(bench, text: str, key: str = "tg:7:1", *, wait: float = 90.0, **options):
    register(bench.registry, db_path=bench.path, timeout=60.0, clock=bench.clock, **options)
    bench.start()
    bench.store.accept(key, "field", METHOD, {"text": text, "day": DAY, "reporter": "staff-7"})
    bench.worker.wake()
    return bench.wait(key, *ENDED, timeout=wait)


def decide(bench, key: str, approved: bool):
    (waiting,) = [a for a in bench.store.pending_approvals() if a.job_key == key]
    bench.store.decide(waiting.approval_id, approved, "owner")
    bench.worker.wake()
    return waiting.prompt, bench.wait(key, "DONE", "DEAD", "REJECTED", timeout=60)


def rows(bench) -> list[tuple]:
    found = bench.store.connection().execute(
        "SELECT job_key, seq, kind, pen, quantity, unit_price, amount, customer, paid, reading "
        "FROM farm_ledger ORDER BY id"
    ).fetchall()
    return [tuple(row) for row in found]


def readings(stub) -> list[str | None]:
    """Which reading each answer request was for, in the order they arrived."""
    return [(task_of(b) or (None,))[0] for b in stub.requests if request_kind(b) == "entry"]


def attempts(bench, key: str = "tg:7:1") -> dict[str, int]:
    return {row.name: row.attempts for row in bench.store.steps(key)}


def test_the_shape_of_the_reply_is_the_last_thing_a_reader_is_told():
    """OpenMinion puts about 17,000 characters of its own before the agent's instructions;
    the message ends with the shape, after the report."""
    for name in ("read", "second_read"):
        message = message_for(name, "we use 4 bag feed")
        assert message.index("we use 4 bag feed") < message.index("End of report.")
        assert '{"events": [' in message.splitlines()[-1]
        assert task_of({"messages": [{"role": "user", "content": message}]}) == (name, "we use 4 bag feed")


def test_the_message_names_every_kind_and_field_after_the_report():
    """The first live reading used kinds and field names of its own ("selling", "crate",
    "price_per_crate"). The instructions list ours, but they sit inside OpenMinion's own
    system text, and the message named none of them. Now it ends with them."""
    for name in ("read", "second_read"):
        tail = message_for(name, "we use 4 bag feed").split("End of report.")[1]
        for kind in KINDS:
            assert f'"kind": "{kind}"' in tail, kind
        for field in FIELDS:
            assert f'"{field}": ' in tail, field
        assert '{"events": [' in tail.splitlines()[-1]


def test_the_message_says_which_fields_are_given_only_when_the_report_states_them():
    """The first reading under the message that lists the fields put the pen of the deaths on
    the feed as well. The instructions say "pen if stated"; the list in the message did not."""
    for name in ("read", "second_read"):
        tail = message_for(name, "x").split("End of report.")[1]
        lines = {line.split('"')[3]: line for line in tail.splitlines() if line.startswith('{"kind"')}
        assert set(lines) == set(KINDS)
        assert "only if" in lines["feed"].split('"pen"')[1]
        assert "only if" in lines["collection"].split('"pen"')[1]
        assert "only if" in lines["sale"].split('"customer"')[1].split('"paid"')[0]
        assert "only if" not in lines["mortality"] and "only if" not in lines["payment"]


def test_no_example_a_reader_is_shown_is_the_reading_of_a_fixture():
    """An example that is also a fixture's answer would be scored as a right reading."""
    shown = " ".join([READER, SECOND_READER, message_for("read", "x"), message_for("second_read", "x")])
    examples = []
    for found in re.findall(r'\{"kind": [^{}]*\}', shown):
        try:
            examples.append(json.loads(found))
        except ValueError:
            pass  # a line with placeholders, not an example
    assert examples, "the instructions show at least one whole example"
    stated = [event for fixture in FIXTURES for event in fixture["events"]]
    for example in examples:
        assert example not in stated, example


def test_an_ordinary_report_is_read_twice_and_recorded_once(stub, bench):
    stub.script = reader(FIXTURES)
    job = run_job(bench, TEXT["m02"])  # "Pen 1: 2 birds dead this morning. Collected 58 crates."
    assert job.state == "DONE", job.error
    assert rows(bench) == [
        ("tg:7:1", 0, "mortality", 1, 2, None, None, None, None, "agree"),
        ("tg:7:1", 1, "collection", 1, 58, None, None, None, None, "agree"),
    ]
    assert job.result == {
        "recorded": 2,
        "lines": ["2 birds died in pen 1", "58 crates collected in pen 1"],
        "reading": "agree",
    }
    assert readings(stub) == ["read", "second_read"]
    assert [row.name for row in bench.store.steps("tg:7:1")] == list(STEPS)


def test_money_is_computed_by_code_from_the_reading(stub, bench):
    stub.script = reader(FIXTURES)
    job = run_job(bench, TEXT["m04"])  # "Mama Tunde buy 15 crate for 5000 each, she never pay"
    assert job.state == "DONE", job.error
    assert rows(bench) == [("tg:7:1", 0, "sale", None, 15, 5000, 75_000, "Mama Tunde", 0, "agree")]
    assert ledger.owing(bench.store.connection()) == {"Mama Tunde": 75_000}


def test_a_number_the_message_does_not_contain_waits_for_the_owner_and_is_recorded_on_approval(stub, bench):
    wrong_price = [{"kind": "sale", "crates": 18, "unit_price": 4800, "paid": True}]
    stub.script = reader(FIXTURES, first={TEXT["m26"]: wrong_price}, second={TEXT["m26"]: wrong_price})
    job = run_job(bench, TEXT["m26"])  # "We don sell 18 crate, 4,600 per crate, cash"
    assert job.state == "WAITING_APPROVAL" and rows(bench) == []
    prompt, job = decide(bench, "tg:7:1", True)
    assert prompt == {
        "message": TEXT["m26"],
        "reading": ["18 crates sold at ₦4,800 = ₦86,400, paid"],
        "reasons": ["sale unit_price 4800 is not in the message"],
    }
    assert job.state == "DONE", job.error
    assert rows(bench) == [("tg:7:1", 0, "sale", None, 18, 4800, 86_400, None, 1, "owner_approved")]
    assert readings(stub) == ["read", "second_read"]  # approving ran no model turn again


def test_a_denied_report_writes_nothing(stub, bench):
    stub.script = reader(FIXTURES)
    job = run_job(bench, TEXT["m19"])  # "20 birds dead in pen 2!!! we don call vet"
    assert job.state == "WAITING_APPROVAL"
    prompt, job = decide(bench, "tg:7:1", False)
    assert prompt["reasons"] == ["20 birds died in pen 2; its average over the last 7 days is 0.0 a day"]
    assert job.state == "REJECTED" and job.error["reason"] == "denied"
    assert rows(bench) == []


def test_two_readings_that_disagree_wait_for_the_owner(stub, bench):
    """Every number of the first reading is in the message, so grounding passes: only the
    second reading shows that pen and count were swapped."""
    swapped = [
        {"kind": "collection", "crates": 49, "pen": 1},
        {"kind": "mortality", "pen": 2, "count": 1},
        {"kind": "feed", "bags": 5, "pen": 1},
    ]
    stub.script = reader(FIXTURES, first={TEXT["m21"]: swapped})
    job = run_job(bench, TEXT["m21"])  # "collected 49 crates pen 1, 2 birds dead pen 1, feed 5 bags pen 1"
    assert job.state == "WAITING_APPROVAL" and rows(bench) == []
    (waiting,) = bench.store.pending_approvals()
    assert waiting.prompt["reasons"] == [
        "mortality pen: first reading 2, second reading 1",
        "mortality count: first reading 1, second reading 2",
    ]


def test_a_second_reading_that_cannot_be_had_is_skipped_and_the_record_is_marked(stub, bench):
    base = reader(FIXTURES)

    def script(body: dict) -> StubReply:
        task = task_of(body)
        if request_kind(body) == "entry" and task and task[0] == "second_read":
            return StubReply(status=502, content="bad gateway")
        return base(body)

    stub.script = script
    job = run_job(bench, TEXT["m03"], second_budget=2)  # "we pack 61 crate egg from pen 2 today"
    assert job.state == "DONE", job.error
    assert rows(bench) == [("tg:7:1", 0, "collection", 2, 61, None, None, None, None, "single_read")]
    assert attempts(bench)["second_read"] == 2
    kinds = [e.kind for e in bench.store.events(job_key="tg:7:1")]
    assert "step_skipped" in kinds


def test_a_single_reading_can_be_sent_to_the_owner_instead(stub, bench):
    base = reader(FIXTURES)

    def script(body: dict) -> StubReply:
        task = task_of(body)
        if request_kind(body) == "entry" and task and task[0] == "second_read":
            return StubReply(status=502, content="bad gateway")
        return base(body)

    stub.script = script
    job = run_job(bench, TEXT["m03"], second_budget=1, single_read="ask_owner")
    assert job.state == "WAITING_APPROVAL" and rows(bench) == []
    (waiting,) = bench.store.pending_approvals()
    assert waiting.prompt["reasons"] == ["only one reading of this report could be had"]


def test_a_message_that_is_not_a_report_is_refused(stub, bench):
    stub.script = reader(FIXTURES)
    job = run_job(bench, TEXT["m13"])  # "good morning oga"
    assert job.state == "REJECTED" and job.error["reason"] == "no farm event in the message"
    assert rows(bench) == [] and readings(stub) == ["read"]  # no second reading of nothing


def test_an_incomplete_reading_is_asked_for_again(stub, bench):
    """A sale without its price cannot be recorded. The turn is tried again; the half
    reading never reaches the ledger."""
    base = reader(FIXTURES)
    half = StubReply(content='{"events": [{"kind": "sale", "crates": 30, "customer": "Chinedu"}]}')

    def script(body: dict) -> StubReply:
        task = task_of(body)
        first_try = attempts(bench).get("read", 0) <= 1
        if request_kind(body) == "entry" and task and task[0] == "read" and first_try:
            return half
        return base(body)

    stub.script = script
    job = run_job(bench, TEXT["m08"])  # "Sold 30 crates to Chinedu at 4.9k, paid in full"
    assert job.state == "DONE", job.error
    assert attempts(bench)["read"] == 2
    assert rows(bench) == [("tg:7:1", 0, "sale", None, 30, 4900, 147_000, "Chinedu", 1, "agree")]
    failed = [e for e in bench.store.events(job_key="tg:7:1") if e.kind == "step_failed"]
    assert [e.data["failure"] for e in failed] == ["validation"]


def test_a_report_that_leaves_out_a_detail_is_refused_with_what_is_missing(stub, bench):
    """A sale whose price is not in the message cannot be read into one, however often
    the model is asked. After three readings, the last by the lenient reader, the job
    ends with the reason, so the staff member can send the price. It does not spend the
    budget of 60 turns and then rest as dead."""
    text = "Sold 30 crates to Chinedu, he will pay tomorrow"
    half = [{"kind": "sale", "crates": 30, "customer": "Chinedu", "paid": False}]
    stub.script = reader(FIXTURES, first={text: half}, second={text: half})
    job = run_job(bench, text)
    assert job.state == "REJECTED", job.error
    assert job.error == {"type": "Reject", "reason": "the reading is incomplete after three tries: sale needs unit_price"}
    assert attempts(bench) == {"read": 3} and rows(bench) == []
    assert readings(stub) == ["read", "read", "read"]


def enveloped(base):
    """`base`, with every answer written as the arguments of OpenMinion's respond call in
    the visible reply: what oss-20b did on Cortensor's Portal in most turns."""

    def script(body: dict) -> StubReply:
        reply = base(body)
        if request_kind(body) != "entry" or reply.status != 200 or not reply.content:
            return reply
        return StubReply(content=json.dumps({"answer": reply.content, "freshness": "local_only"}))

    return script


def test_a_reading_written_as_openminions_respond_arguments_is_read_at_the_first_try(stub, bench):
    stub.script = enveloped(reader(FIXTURES))
    job = run_job(bench, TEXT["m02"])  # "Pen 1: 2 birds dead this morning. Collected 58 crates."
    assert job.state == "DONE", job.error
    assert rows(bench) == [
        ("tg:7:1", 0, "mortality", 1, 2, None, None, None, None, "agree"),
        ("tg:7:1", 1, "collection", 1, 58, None, None, None, None, "agree"),
    ]
    assert attempts(bench)["read"] == 1 and attempts(bench)["second_read"] == 1
    assert readings(stub) == ["read", "second_read"]


def test_an_incomplete_reading_inside_the_envelope_is_still_asked_for_three_times(stub, bench):
    text = "Sold 30 crates to Chinedu, he will pay tomorrow"
    half = [{"kind": "sale", "crates": 30, "customer": "Chinedu", "paid": False}]
    stub.script = enveloped(reader(FIXTURES, first={text: half}, second={text: half}))
    job = run_job(bench, text)
    assert job.state == "REJECTED", job.error
    assert job.error == {"type": "Reject", "reason": "the reading is incomplete after three tries: sale needs unit_price"}
    assert attempts(bench) == {"read": 3} and rows(bench) == []


def test_a_second_reading_that_stays_incomplete_does_not_refuse_a_complete_first_one(stub, bench):
    text = TEXT["m08"]  # "Sold 30 crates to Chinedu at 4.9k, paid in full"
    half = [{"kind": "sale", "crates": 30, "customer": "Chinedu", "paid": True}]
    stub.script = reader(FIXTURES, second={text: half})
    job = run_job(bench, text, second_budget=4)
    assert job.state == "DONE", job.error
    assert rows(bench) == [("tg:7:1", 0, "sale", None, 30, 4900, 147_000, "Chinedu", 1, "single_read")]


def test_a_job_without_a_text_or_a_day_is_refused(stub, bench):
    stub.script = reader(FIXTURES)
    register(bench.registry, db_path=bench.path, timeout=60.0, clock=bench.clock)
    bench.start()
    bench.store.accept("no-text", "field", METHOD, {"day": DAY})
    bench.store.accept("no-day", "field", METHOD, {"text": TEXT["m02"]})
    bench.worker.wake()
    assert bench.wait("no-text", *ENDED).error["reason"] == "the input needs the text of the report"
    assert bench.wait("no-day", *ENDED).error["reason"] == "the input needs the day of the report as YYYY-MM-DD"
    assert rows(bench) == [] and readings(stub) == []


def test_every_fixture_message_ends_as_its_expected_events(stub, bench):
    """All 30 messages through the whole workflow against the stand-in reader: reports
    that raise nothing are recorded, the rest wait for the owner or are refused, and what
    is recorded is exactly what each message states."""
    stub.script = reader(FIXTURES)
    register(bench.registry, db_path=bench.path, timeout=60.0, clock=bench.clock)
    bench.start()
    for fixture in FIXTURES:
        bench.store.accept(fixture["id"], "field", METHOD, {"text": fixture["text"], "day": DAY})
    bench.worker.wake()
    states = {f["id"]: bench.wait(f["id"], *ENDED, timeout=240).state for f in FIXTURES}
    waiting = sorted(k for k, s in states.items() if s == "WAITING_APPROVAL")
    assert sorted(k for k, s in states.items() if s == "REJECTED") == ["m13"]
    # many deaths (m01, m19), a price far from usual (m16), an unknown customer (m24)
    assert set(waiting) >= {"m01", "m16", "m19", "m24"}
    recorded = {key for key, *_ in rows(bench)}
    assert recorded == {k for k, s in states.items() if s == "DONE"}
    for fixture in FIXTURES:
        if states[fixture["id"]] == "DONE":
            count = sum(1 for key, *_ in rows(bench) if key == fixture["id"])
            assert count == len(fixture["events"]), fixture["id"]
