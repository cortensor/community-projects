"""A request the provider refuses for good (HTTP 413: too large), against the offline stub.

Seen live on 2026-12-19: Groq's free plan refused every answer request of an OpenMinion
agent as too large for its allowance of tokens per minute. OpenMinion sent each refused
request nine times, and the job then tried the turn again and again. Sending the same
request once more cannot help, so the job rests at the first refusal.
"""

from __future__ import annotations

import time

import pytest
from openminion import Agent, ProviderError

from outlast.errors import classify
from outlast.testing.stub_model import StubReply
from outlast.workflow import step, workflow
from tests.unit.helpers import Bench

pytestmark = pytest.mark.slow

TOO_LARGE = "Request too large for model `stub-1` on tokens per minute (TPM): Limit 8000, Requested 11025"


def test_openminion_names_the_status_of_a_refused_request(stub):
    """Pins what outlast.errors.classify reads: the public `code`, and the status in the text."""
    stub.script = lambda body: StubReply(status=413, content=TOO_LARGE)
    with pytest.raises(ProviderError) as caught, Agent(
        instructions="Be brief.", session_id=f"refused-{time.time_ns()}"
    ) as agent:
        agent.run("say hi", timeout_seconds=300)
    assert caught.value.code == "PROVIDER_ERROR"
    assert "request failed with HTTP 413" in str(caught.value)
    assert classify(caught.value) == "fatal"


def test_a_refused_request_ends_the_job_at_its_first_attempt(stub, tmp_path):
    stub.script = lambda body: StubReply(status=413, content=TOO_LARGE)
    bench = Bench(tmp_path)
    try:
        @workflow("wf", registry=bench.registry)
        class Flow:
            @step(kind="model", max_attempts=5)
            def ask(ctx):
                make = lambda runtime: Agent(  # noqa: E731
                    instructions="Be brief.", session_id=f"refused-{time.time_ns()}", runtime=runtime
                )
                return ctx.agent_turn(make, "say hi").text

        bench.start()
        bench.submit()
        job = bench.wait("k1", "DEAD", timeout=300)
        assert job.error["type"] == "ProviderError" and "HTTP 413" in job.error["message"]
        (row,) = bench.store.steps("k1")
        assert row.attempts == 1  # five were allowed
    finally:
        bench.close()
