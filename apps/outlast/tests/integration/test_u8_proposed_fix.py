"""The fix proposed upstream for U8, tried on the pinned OpenMinion: with one lock around
`MigrationRunner.migrate`, agents that first run at the same moment stop failing in the
Alembic migrations, no process is killed and no home is left unusable.

The reproduction applies that lock inside its own child processes when given `--with-lock`;
nothing in the installed package is changed. Without the flag the same script fails
(tests/canaries/test_agent_start.py).

The lock does not make every run answer. Over three saved runs (1,600 agent runs) eight
still failed, in two places the lock does not cover, both inside an agent's first turn in
a new home: the session store's own migration record (`UNIQUE constraint failed:
migrations.version`) and the set-up of a new connection (`database is locked`). The saved
outputs are in docs/upstream/repro/. This test allows those two and nothing else.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.slow, pytest.mark.timeout(900)]

REPRO = Path(__file__).parents[2] / "docs" / "upstream" / "repro" / "u8_concurrent_agent_start.py"
STILL_SEEN = {
    "IntegrityError: UNIQUE constraint failed: migrations.version",
    "OperationalError: database is locked",
}


def test_u8_with_one_lock_around_the_migrations_the_migration_failures_are_gone():
    done = subprocess.run(
        [sys.executable, str(REPRO), "--with-lock"], capture_output=True, text=True, timeout=840
    )
    assert done.returncode == 0, done.stderr[-2000:]
    out = done.stdout
    assert "with the proposed lock" in out
    assert "Alembic upgrade failed" not in out and "DbIdentityError" not in out, out[-1500:]
    assert "processes killed by a signal: 0 of 4; homes unusable afterwards: 0 of 4" in out, out[-1500:]
    failed, total = map(int, re.search(r"runs that failed: (\d+) of (\d+)", out).groups())
    assert total == 320 and failed <= 5, out[-1500:]
    kinds = {kind for kind in re.findall(r"^  \d+ x (.+)$", out, flags=re.M) if kind != "ok"}
    assert kinds <= STILL_SEEN, kinds
