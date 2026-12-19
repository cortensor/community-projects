"""The benchmark's job: K model calls and one ledger write, as a one-shot function (for the
stock-A2A arms) and as an Outlast workflow."""

from __future__ import annotations

import pytest

from outlast.chaos import workload
from outlast.errors import Transient
from outlast.hashing import input_sha256
from outlast.testing.stub_model import StubModel, StubReply
from tests.unit.helpers import Bench


@pytest.fixture
def provider():
    with StubModel() as stub:
        yield stub


def failing_first(n: int):
    seen = {"count": 0}

    def script(body: dict) -> StubReply:
        seen["count"] += 1
        return StubReply(status=502, content="bad gateway") if seen["count"] <= n else StubReply(content="ok")

    return script


def test_model_call_returns_the_text_and_turns_every_failure_into_transient(provider):
    assert workload.model_call(provider.url, "hello", timeout=5) == "ok"
    provider.script = failing_first(1)
    with pytest.raises(Transient):
        workload.model_call(provider.url, "hello", timeout=5)
    with pytest.raises(Transient):
        workload.model_call("http://127.0.0.1:1/v1", "hello", timeout=1)


def test_inner_attempts_come_from_the_installed_openminion():
    from openminion.modules.llm.config import RetryConfig

    assert workload.inner_attempts() == 1 + RetryConfig().max_retries == 3


def test_one_shot_retries_each_call_and_fails_whole_when_one_call_runs_out(provider):
    provider.script = failing_first(2)
    assert workload.run_one_shot(provider.url, {"n": 1}, steps=3, attempts=3, timeout=5) == ["ok"] * 3
    assert len(provider.requests) == 5  # 2 failures + 3 successes

    provider.requests.clear()
    provider.script = failing_first(3)
    with pytest.raises(Transient):
        workload.run_one_shot(provider.url, {"n": 1}, steps=3, attempts=3, timeout=5)
    assert len(provider.requests) == 3  # the first call used all its attempts; nothing after it ran


def test_brief_workflow_checkpoints_each_call_and_writes_one_ledger_row(provider, tmp_path):
    bench = Bench(tmp_path)
    bench.store.connection().execute(workload.LEDGER_SQL)
    workload.register_brief(bench.registry, provider_url=provider.url, steps=3, attempts=1, timeout=5)
    provider.script = failing_first(4)  # more failures than any one step's inner attempts
    bench.start()
    bench.submit("job-1", workload.METHOD, n=7)
    job = bench.wait("job-1", "DONE", timeout=20)
    assert [s.name for s in bench.store.steps("job-1")] == ["s1", "s2", "s3", "commit"]
    rows = bench.store.connection().execute("SELECT business_key, input_sha256 FROM chaos_ledger").fetchall()
    assert [tuple(r) for r in rows] == [("job-1", input_sha256(workload.METHOD, {"n": 7}))]
    assert job.result == 1
    assert len(provider.requests) == 7  # 4 failures + exactly one success per step: no step ran twice
    bench.close()
