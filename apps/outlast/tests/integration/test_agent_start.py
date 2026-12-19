"""Real OpenMinion agents started from several threads at once (offline stub).

Without Outlast building their runtimes one at a time this is what kills the Farmhand
office now and then: see docs/upstream/U8-concurrent-agent-start.md and the canary in
tests/canaries. The runtimes are built through OpenMinion's public APIRuntime.
"""

from __future__ import annotations

import collections
import threading
import time

import pytest
from openminion import Agent

from outlast.agent_turn import run_turn
from tests.unit.test_turn_start import Ctx

pytestmark = pytest.mark.slow

THREADS, TURNS_EACH = 3, 40


def test_turns_started_from_three_threads_at_once_all_answer(stub):
    outcomes: collections.Counter[str] = collections.Counter()
    lock = threading.Lock()

    def turns() -> None:
        for _ in range(TURNS_EACH):
            try:
                run_turn(
                    Ctx(),
                    lambda runtime: Agent(
                        instructions="Be brief.", session_id=f"start-{time.time_ns()}", runtime=runtime
                    ),
                    "say hi",
                )
                outcome = "ok"
            except Exception as exc:  # noqa: BLE001 - every kind of failure is counted
                outcome = f"{type(exc).__name__}: {str(exc)[:120]}"
            with lock:
                outcomes[outcome] += 1

    threads = [threading.Thread(target=turns) for _ in range(THREADS)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert dict(outcomes) == {"ok": THREADS * TURNS_EACH}
    with Agent(instructions="Be brief.") as agent:  # and the home is still usable afterwards
        assert agent.run("say hi").text
