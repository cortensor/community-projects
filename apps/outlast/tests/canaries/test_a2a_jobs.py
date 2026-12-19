"""Upstream canaries: each test asserts that a bug in OpenMinion's A2A background jobs
STILL reproduces on the pinned version. When a release fixes one, its canary fails and
names the Outlast workaround that can be simplified or removed.

Reproduced on openminion==0.1.27 over real HTTP with real process kills.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
from openminion.modules.a2a.errors import A2AError
from openminion.modules.a2a.models import Envelope
from openminion.modules.a2a.transport import HTTPTransport

from outlast.testing import procs
from outlast.testing.bystander import a2actl_agents_list

pytestmark = [pytest.mark.canary, pytest.mark.slow]

SERVER = str(Path(__file__).with_name("a2a_probe_server.py"))
TOKEN = "t" * 32


class Office:
    def __init__(self, tmp_path: Path, name: str, stale: int = 300, mode: str = "ok"):
        self.db = tmp_path / f"{name}.db"
        self.log = tmp_path / f"{name}.log"
        self.proc = procs.spawn([sys.executable, SERVER, str(self.db), str(stale), str(self.log), mode])
        self.transport = HTTPTransport(f"http://127.0.0.1:{self.proc.port}", token=TOKEN)

    def effects(self) -> list[str]:
        return self.log.read_text().splitlines() if self.log.exists() else []


def envelope(params: dict, key: str = "tg:1:1", sender: str = "farm.field", kind: str = "job.start") -> Envelope:
    return Envelope.new(
        from_agent=sender, to_agent="farm.office", to_capability=None, type=kind,
        method="ledger.ingest", params=params, idempotency_key=key, timeout_ms=5000,
    )


def wait_terminal(transport: HTTPTransport, task_id: str, seconds: float = 10.0):
    deadline = time.time() + seconds
    job = transport.job_status(task_id)
    while not job.is_terminal() and time.time() < deadline:
        time.sleep(0.1)
        job = transport.job_status(task_id)
    return job


def test_b1_failed_job_is_permanent_for_its_key(tmp_path):
    """Outlast workaround: A2A keys carry an attempt number ("<job_key>~s<n>") and the
    durable job store, not the A2A job record, decides whether work is retried."""
    office = Office(tmp_path, "b1", mode="boom")
    first = office.transport.job_start(envelope({"sold": 20}))
    assert wait_terminal(office.transport, first).state == "FAILED"
    office.proc.kill()

    office = Office(tmp_path, "b1", mode="ok")  # the provider has recovered
    again = office.transport.job_start(envelope({"sold": 20}))
    job = wait_terminal(office.transport, again)
    assert again == first
    assert job.state == "FAILED"
    assert job.error["code"] == "JOB_FAILED"
    assert office.effects() == ["START farm.field {'sold': 20}"]  # the handler never ran again


def test_b2_killed_job_is_never_resumed(tmp_path):
    """Outlast workaround: the job's input is stored at acceptance and the worker requeues
    unfinished jobs on start."""
    office = Office(tmp_path, "b2", stale=3)
    first = office.transport.job_start(envelope({"sold": 20, "sleep": 60}))
    time.sleep(1.0)
    office.proc.kill()

    office = Office(tmp_path, "b2", stale=3)
    again = office.transport.job_start(envelope({"sold": 20, "sleep": 60}))
    assert again == first
    time.sleep(4.0)
    job = office.transport.job_status(first)
    assert job.state == "FAILED"
    assert job.error["code"] == "STALE_JOB"
    effects = office.effects()
    assert len([e for e in effects if e.startswith("START")]) == 1
    assert not [e for e in effects if e.startswith("COMMIT")]


def test_b3_queued_jobs_lost_on_kill(tmp_path):
    """Outlast workaround: submit is a direct call that stores the job durably; A2A's
    in-memory queue never holds unaccepted work."""
    office = Office(tmp_path, "b3", stale=3)
    ids = [office.transport.job_start(envelope({"n": i, "sleep": 60}, key=f"k{i}")) for i in range(12)]
    time.sleep(1.0)
    office.proc.kill()

    office = Office(tmp_path, "b3", stale=3)
    time.sleep(4.0)
    states = [office.transport.job_status(i).state for i in ids]
    assert states == ["FAILED"] * 12
    assert len(office.effects()) == 8  # only 8 handlers ever started; 4 jobs never ran at all


def test_b4_job_key_reuse_ignores_arguments_and_sender(tmp_path):
    """Outlast workaround: submit goes through a direct call, and every reply echoes
    job_key, input_sha256 and sender, which the sender verifies."""
    office = Office(tmp_path, "b4")
    first = office.transport.job_start(envelope({"sold": 20}))
    wait_terminal(office.transport, first)

    changed = office.transport.job_start(envelope({"sold": 999}))
    assert changed == first
    assert wait_terminal(office.transport, changed).result_inline["recorded"] == {"sold": 20}

    other = office.transport.job_start(envelope({"secret": "B"}, sender="other.agent"))
    assert other == first
    assert wait_terminal(office.transport, other).result_inline["for"] == "farm.field"

    # Direct calls do reject the same reuse (fixed upstream in PR #670).
    office.transport.call(envelope({"sold": 20}, key="c", kind="call"))
    with pytest.raises(A2AError) as raised:
        office.transport.call(envelope({"sold": 999}, key="c", kind="call"))
    assert raised.value.code == "IDEMPOTENCY_CONFLICT"


def test_b5_read_only_cli_fails_a_live_job_and_discards_its_result(tmp_path):
    """Outlast workaround: a heartbeat keeper thread refreshes heartbeat_at on open A2A
    jobs, and A2A jobs carry only the optional live view, never the work itself."""
    office = Office(tmp_path, "b5", stale=3)
    task = office.transport.job_start(envelope({"sold": 20, "sleep": 8}))
    time.sleep(4.5)
    assert office.transport.job_status(task).state == "RUNNING"

    listed = a2actl_agents_list(Path(office.db), stale=3, work_dir=tmp_path)
    assert listed.returncode == 0, listed.stdout + listed.stderr

    job = office.transport.job_status(task)
    assert job.state == "FAILED"
    assert job.error["code"] == "STALE_JOB"

    time.sleep(5.0)  # the handler finishes its work regardless
    job = office.transport.job_status(task)
    assert "COMMIT farm.field {'sold': 20, 'sleep': 8}" in office.effects()
    assert job.state == "FAILED"
    assert job.result_inline is None
