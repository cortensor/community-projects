"""Upstream canary U8: on the pinned OpenMinion, agents that first run at the same moment in
one process break each other, and every agent's first run leaves two database snapshots
(the snapshots are upstream issue #1125).

It runs the standalone reproduction, in homes of its own, and reads what it prints. When a
release fixes this, the canary fails: `outlast.agent_turn.starting()` can then go.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.canary, pytest.mark.slow, pytest.mark.timeout(900)]

REPRO = Path(__file__).parents[2] / "docs" / "upstream" / "repro" / "u8_concurrent_agent_start.py"


@pytest.fixture(scope="module")
def printed() -> str:
    done = subprocess.run([sys.executable, str(REPRO)], capture_output=True, text=True, timeout=840)
    assert done.returncode == 0, done.stderr[-2000:]
    return done.stdout


def test_u8_every_agents_first_run_leaves_two_database_snapshots(printed):
    assert "3 agents, one after another: 6 new snapshot files" in printed
    assert "policy/policy.db.bak" in printed and "authored_tools/store.sqlite.bak" in printed


def test_u8_agents_first_running_at_the_same_moment_break_each_other(printed):
    failed, total = map(int, re.search(r"runs that failed: (\d+) of (\d+)", printed).groups())
    assert total == 320
    assert failed >= 1, "no run failed: OpenMinion may now lock its migrations; outlast.agent_turn.starting() can go"
    assert "Alembic upgrade failed for module" in printed or "Fatal Python error" in printed
