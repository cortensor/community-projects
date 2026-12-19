"""Upstream canary U6: on the pinned OpenMinion, A2A has no read-only message type. Reading
another agent's state is a `call`, a call needs an idempotency key, a key used again
returns the answer stored the first time, and every new key leaves a stored row that
nothing removes.

It runs the standalone reproduction and reads what it prints. When a release adds a read
that leaves nothing behind, the canary fails: the fresh key per status request in
`outlast.deliverer` and the rotation of the A2A state file in `outlast.a2a_adapter` can go.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.canary

REPRO = Path(__file__).parents[2] / "docs" / "upstream" / "repro" / "u6_reads_leave_rows.py"


@pytest.fixture(scope="module")
def printed() -> str:
    done = subprocess.run([sys.executable, str(REPRO)], capture_output=True, text=True, timeout=100)
    assert done.returncode == 0, done.stderr[-2000:]
    return done.stdout


def test_u6_a_read_needs_a_key_and_a_key_used_again_returns_the_old_answer(printed):
    assert "read without a key -> INVALID_ARGUMENT" in printed
    again = next(line for line in printed.splitlines() if line.startswith("read, key r1 again"))
    # The state was 90 by then; the stored answer of the first read came back instead.
    assert "'cached': True" in again and "'progress': 10" in again
    fresh = next(line for line in printed.splitlines() if line.startswith("read, key r2"))
    assert "'cached': False" in fresh and "'progress': 90" in fresh


def test_u6_every_read_leaves_a_stored_row_that_nothing_removes(printed):
    assert "after 2 fresh-key reads: rows=2 " in printed
    rows = int(re.search(r"after 1000 more reads:\s+rows=(\d+) ", printed).group(1))
    assert rows == 1002, "reads no longer leave a row each: U6 may be fixed upstream"
