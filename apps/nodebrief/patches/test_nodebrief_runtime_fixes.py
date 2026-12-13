"""Regression tests for the four runtime issues found while building NodeBrief."""

from __future__ import annotations

import asyncio
import os

import pytest

from openminion.modules.brain.runtime.verification.policy import _contains_dated_evidence
from openminion.modules.storage.runtime.session_store.turn_leases import _owner_is_dead
from openminion.services.runtime.ingress.execution import run_with_idle_timeout
from openminion.modules.brain.interfaces import ApprovalRequiredError
from openminion.services.runtime.ingress.types import TurnTimeoutError


def test_iso_timestamps_under_any_key_count_as_dated_evidence():
    assert _contains_dated_evidence({"ts": "2026-12-12T00:00:00Z"})
    assert _contains_dated_evidence({"started_at": "2026-12-12"})
    assert _contains_dated_evidence({"rows": [{"window": "2026-12-12", "n": 1}]})
    assert not _contains_dated_evidence({"rows": [{"n": 1}]})


def test_approval_required_error_carries_the_request():
    error = ApprovalRequiredError("write_brief", {"filename": "brief.md"}, "ap-1")
    assert error.tool_name == "write_brief"
    assert error.tool_args == {"filename": "brief.md"}
    assert error.approval_id == "ap-1"
    assert "write_brief" in str(error)


def test_dead_owner_is_detected_and_live_owner_is_not():
    assert _owner_is_dead("gateway:999999:req-1") is True
    assert _owner_is_dead(f"gateway:{os.getpid()}:req-2") is False
    assert _owner_is_dead("no-pid-here") is False


def test_idle_timeout_lets_a_slow_but_progressing_turn_finish():
    async def main():
        clock = {"last": asyncio.get_running_loop().time()}

        async def slow_but_alive():
            for _ in range(12):
                await asyncio.sleep(0.05)
                clock["last"] = asyncio.get_running_loop().time()
            return "done"

        return await run_with_idle_timeout(
            slow_but_alive,
            idle_timeout_s=0.2,
            progress_clock=lambda: clock["last"],
            poll_s=0.02,
        )

    assert asyncio.run(main()) == "done"


def test_idle_timeout_stops_a_silent_turn():
    async def main():
        clock = {"last": asyncio.get_running_loop().time()}

        async def silent():
            await asyncio.sleep(10)

        with pytest.raises(TurnTimeoutError):
            await run_with_idle_timeout(
                silent,
                idle_timeout_s=0.15,
                progress_clock=lambda: clock["last"],
                poll_s=0.02,
            )

    asyncio.run(main())
