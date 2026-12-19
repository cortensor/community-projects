"""`outlast report`: a summary of what a job store and a sender's outbox recorded."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys

import pytest

from outlast.a2a_adapter import Unreachable
from outlast.errors import Fatal, Transient
from outlast.report import render, summarize, summarize_outbox
from outlast.workflow import step, workflow
from tests.unit.helpers import Bench
from tests.unit.test_deliverer import Rig


@pytest.fixture
def bench(tmp_path):
    b = Bench(tmp_path)
    yield b
    b.close()


def three_steps(bench: Bench) -> None:
    """Three steps with a turn each. The second fails twice before it answers, the second
    time through the fallback."""

    @workflow("wf", registry=bench.registry)
    class Flow:
        @step(kind="model")
        def one(ctx):
            ctx.event("agent_turn", ok=True, seconds=1.0, used_fallback=False)
            return 1

        @step(kind="model")
        def two(ctx):
            if ctx.attempt <= 2:
                ctx.event("agent_turn", ok=False, seconds=0.5, used_fallback=False, error_type="ProviderError")
                raise Transient("no answer")
            ctx.event("agent_turn", ok=True, seconds=2.0, used_fallback=True)
            return 2

        @step(kind="model")
        def three(ctx):
            ctx.event("agent_turn", ok=True, seconds=9.0, used_fallback=False)
            return 3


def finished(bench: Bench) -> dict:
    three_steps(bench)
    bench.start()
    bench.submit("k1")
    assert bench.wait("k1", "DONE", "DEAD").state == "DONE"
    return summarize(bench.path)


def test_summary_counts_jobs_steps_attempts_and_failures(bench):
    summary = finished(bench)
    assert summary["jobs"] == {"DONE": 1}
    assert list(summary["steps"]) == ["one", "two", "three"]  # in the order they run
    assert summary["steps"]["two"] == {"runs": 1, "attempts_total": 3, "attempts_max": 3, "failed": {"Transient": 2}}
    assert summary["steps"]["one"] == {"runs": 1, "attempts_total": 1, "attempts_max": 1, "failed": {}}


def test_turn_success_rate_and_spread(bench):
    turns = finished(bench)["turns"]
    assert (turns["attempted"], turns["ok"], turns["success_rate"]) == (5, 3, 0.6)
    assert turns["seconds"] == {"n": 3, "p50": 2.0, "p95": 9.0, "max": 9.0}  # of the turns that answered
    assert turns["errors"] == {"ProviderError": 2}
    assert turns["fallback_used"] == 1


def test_turns_not_repeated_counts_what_a_restart_from_the_top_would_redo(bench):
    # Step two failed twice, each time after step one's turn had answered. A script that
    # starts again from the top after a failure would have run that turn twice more.
    assert finished(bench)["turns_not_repeated"] == 2


def test_seconds_to_done_are_on_the_stores_clock(bench):
    spread = finished(bench)["seconds_to_done"]
    assert spread["n"] == 1 and 0 < spread["p50"] <= spread["p95"] <= spread["max"]
    job = bench.store.get("k1")
    assert spread["max"] == pytest.approx(job.updated_at - job.created_at, abs=1.0)


def test_dead_jobs_are_counted_by_cause(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step(kind="model")
        def one(ctx):
            ctx.event("agent_turn", ok=True, seconds=1.0, used_fallback=False)

        @step
        def two(ctx):
            raise Fatal("the ledger is gone")

    bench.start()
    bench.submit("k1")
    bench.wait("k1", "DEAD")
    summary = summarize(bench.path)
    assert summary["jobs"] == {"DEAD": 1} and summary["dead"] == {"Fatal": 1}
    assert summary["steps"]["two"]["failed"] == {"Fatal": 1}
    assert summary["seconds_to_done"] == {"n": 0, "p50": None, "p95": None, "max": None}
    assert summary["turns_not_repeated"] == 0  # the job was not tried again, so nothing was saved


def test_a_store_without_turns_has_no_success_rate(bench):
    @workflow("wf", registry=bench.registry)
    class Flow:
        @step
        def only(ctx):
            return 1

    bench.start()
    bench.submit("k1")
    bench.wait("k1", "DONE")
    summary = summarize(bench.path)
    assert summary["turns"]["attempted"] == 0 and summary["turns"]["success_rate"] is None
    assert "No agent turn was recorded." in render(summary)


def test_render_shows_the_numbers(bench):
    text = render(finished(bench))
    for part in ("| DONE | 1 |", "| two | 1 | 3 | 3 | Transient: 2 |", "3 of 5 (60.0 %)", "ProviderError: 2",
                 "Turns a restart from the top would have run again: 2"):
        assert part in text, part


def test_render_can_leave_the_seconds_out(bench):
    """A store written on a sped-up clock has seconds that mean nothing to a reader."""
    summary = finished(bench)
    assert "Seconds" in render(summary)
    text = render(summary, seconds=False)
    assert "econds" not in text and "3 of 5 (60.0 %)" in text and "Jobs resting as dead" in text


def test_summarize_leaves_a_closed_store_exactly_as_it_was(bench):
    finished(bench)
    bench.close()
    folder = bench.path.parent

    def state() -> dict[str, str]:
        return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.iterdir())}

    before = state()
    assert summarize(bench.path)["jobs"] == {"DONE": 1}
    assert state() == before  # no byte changed and no side file appeared


def test_summarize_reads_a_store_while_a_worker_has_it_open(bench):
    summary = finished(bench)  # the worker is still running and the store is open
    assert bench.worker is not None and summary["jobs"] == {"DONE": 1}
    bench.submit("k2")
    bench.wait("k2", "DONE")
    assert summarize(bench.path)["jobs"] == {"DONE": 2}


def command(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "outlast", "report", *args], capture_output=True, text=True, timeout=60)


def test_the_command_prints_and_a_wrong_file_is_refused(bench, tmp_path):
    finished(bench)
    done = command(str(bench.path))
    assert done.returncode == 0 and "| DONE | 1 |" in done.stdout
    as_json = command(str(bench.path), "--json")
    assert as_json.returncode == 0 and json.loads(as_json.stdout)["store"]["jobs"] == {"DONE": 1}

    not_a_store = tmp_path / "notes.db"
    not_a_store.write_text("this is not a database\n" * 40)
    for path, words in ((not_a_store, "not an Outlast job store"), (tmp_path / "missing.db", "no such file")):
        refused = command(str(path))
        assert refused.returncode == 2 and words in refused.stderr and refused.stdout == ""
    assert not (tmp_path / "missing.db").exists()  # asking about a file does not create it

    other_table = tmp_path / "other.db"
    import sqlite3
    conn = sqlite3.connect(other_table)
    conn.execute("CREATE TABLE notes (x)")
    conn.commit()
    conn.close()
    refused = command(str(other_table))
    assert refused.returncode == 2 and "not an Outlast job store" in refused.stderr


def test_outbox_summary_counts_rows_by_state_and_what_went_wrong(tmp_path):
    rig = Rig(tmp_path)
    for key in ("k1", "k2", "k3", "k4"):
        rig.outbox.submit(key, "ledger.ingest", {"text": key})
    # First pass: k1 is accepted; k2's submit gets an error answer; k3 is held by the worker
    # with other input (a conflict); k4's submit gets no answer.
    rig.worker.jobs["k3"] = {"state": "ACCEPTED", "job_key": "k3", "input_sha256": "0" * 64, "sender": "farm.field"}
    rig.worker.script = [None, {"state": "ERROR", "error_type": "Busy", "retryable": True}, None, Unreachable("down")]
    rig.step()
    assert {key: rig.row(key).state for key in ("k1", "k2", "k3", "k4")} == {
        "k1": "ACCEPTED", "k2": "QUEUED", "k3": "CONFLICT", "k4": "QUEUED"}
    # Second pass, 400 s later: k1 has finished; k2 and k4 are accepted now.
    rig.worker.jobs["k1"].update(state="DONE", result={"rows": 1})
    rig.step(400)
    # Third pass: the worker cannot be reached.
    rig.worker.script = [Unreachable("down")] * 4
    rig.step(400)

    summary = summarize_outbox(rig.path)
    assert summary["rows"] == {"ACCEPTED": 2, "CONFLICT": 1, "DONE": 1}
    assert summary["error_answers_at_submit"] == 1   # k2 needed a second submit key
    assert summary["without_an_answer_now"] == 1     # the pass ends at the first row that gets no answer
    assert summary["needs_attention"] == {"CONFLICT": 1}
    assert summary["unreachable_since"] == rig.clock.t
    assert summary["seconds_to_settle"] == {"n": 2, "p50": 0.0, "p95": 400.0, "max": 400.0}  # k3 at once, k1 after 400 s
    rig.outbox.close()

    text = render(None, summary)
    assert "| CONFLICT | 1 |" in text and "No answer from the worker since" in text
    assert "Turns" not in text  # no store given, so no store tables


def test_the_command_takes_an_outbox_alone_or_with_a_store(bench, tmp_path):
    finished(bench)
    rig = Rig(tmp_path / "sender")
    rig.outbox.submit("k1", "ledger.ingest", {"text": "x"})
    rig.step()
    rig.outbox.close()
    both = command(str(bench.path), "--outbox", str(rig.path))
    assert both.returncode == 0 and "| DONE | 1 |" in both.stdout and "| ACCEPTED | 1 |" in both.stdout
    alone = command("--outbox", str(rig.path))
    assert alone.returncode == 0 and "| ACCEPTED | 1 |" in alone.stdout and "Turns" not in alone.stdout
    neither = command()
    assert neither.returncode == 2 and "store" in neither.stderr
    wrong = command(str(bench.path), "--outbox", str(bench.path))
    assert wrong.returncode == 2 and "not an Outlast outbox" in wrong.stderr
