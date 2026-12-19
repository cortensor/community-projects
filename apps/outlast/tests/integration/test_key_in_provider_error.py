"""A provider that repeats the key it was sent in its error (offline stub).

Outlast's own files must not hold it. OpenMinion's do: it stores the provider's error
text with the turn, which is the finding written up in WHAT_WE_LEARNED.md.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from openminion import Agent

from outlast.testing.stub_model import StubReply
from outlast.workflow import step, workflow
from tests.unit.helpers import Bench

pytestmark = pytest.mark.slow

KEY = "gsk_FAKEKEY0123456789abcdefXYZ"


def holding(folder: Path, secret: str) -> list[str]:
    found = []
    for path in sorted(folder.rglob("*")):
        try:
            if path.is_file() and secret.encode() in path.read_bytes():
                found.append(str(path.relative_to(folder)))
        except OSError:
            continue
    return found


def test_the_key_stays_out_of_outlasts_files_and_openminion_keeps_it_in_its_own(stub, om_env, tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", KEY)
    stub.script = lambda body: StubReply(status=401, content=f"Incorrect API key provided: {KEY}")
    bench = Bench(tmp_path)
    try:
        @workflow("wf", registry=bench.registry)
        class Flow:
            @step(kind="model", max_attempts=2)
            def ask(ctx):
                make = lambda runtime: Agent(  # noqa: E731
                    instructions="Be brief.", session_id=f"key-{time.time_ns()}", runtime=runtime
                )
                return ctx.agent_turn(make, "say hi").text

        bench.start()
        bench.submit()
        job = bench.wait("k1", "DEAD", timeout=60)
        assert job.error["type"] == "ProviderError" and KEY not in job.error["message"]
        assert "Incorrect API key provided: ***" in job.error["message"]
    finally:
        bench.close()
    assert holding(tmp_path, KEY) == []
    kept = holding(Path(om_env["OPENMINION_HOME"]), KEY)
    assert any(name.endswith(".db") or ".db-" in name for name in kept), kept
