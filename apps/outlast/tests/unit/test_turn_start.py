"""Outlast builds each agent's OpenMinion runtime one at a time.

OpenMinion 0.1.27 runs its storage migrations when a runtime is built, with no lock. Two
builds at once fail, can leave the OpenMinion home unusable and can kill the process
(docs/upstream/U8-concurrent-agent-start.md). The build is the short part of a turn, so it
is what Outlast serialises: it builds the runtime itself, through OpenMinion's public
`APIRuntime`, and hands it to the factory. The model calls still overlap.
"""

from __future__ import annotations

import subprocess
import sys

import pytest

from outlast import agent_turn

TRY_LOCK = (
    "import fcntl, sys\n"
    "handle = open(sys.argv[1], 'a+')\n"
    "try:\n"
    "    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
    "except OSError:\n"
    "    sys.exit(7)\n"
)


class Ctx:
    """The little of a step context that a turn uses."""

    validation_failures = 0
    job_key, _seq = "job", 0

    def __init__(self) -> None:
        self.events: list[tuple[str, dict]] = []
        self._store = self

    def event(self, kind: str, **data) -> None:
        self.events.append((kind, data))

    def step_set_ids(self, *args, **ids) -> None:
        pass


class Result:
    output = None
    text = "hi"
    session_id = run_id = thread_id = None


class Runtime:
    def __init__(self, seen: list) -> None:
        self.seen = seen

    def close(self) -> None:
        self.seen.append("closed")


class Agent:
    def __init__(self, seen: list, runtime: Runtime | None = None) -> None:
        self.seen, self.runtime = seen, runtime

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> bool:
        return False

    def run(self, message: str, **options) -> Result:
        self.seen.append(("run", agent_turn.STARTING.locked()))
        return Result()


@pytest.fixture
def seen(monkeypatch) -> list:
    """What happened, in order. The runtime Outlast would build is replaced by a recorder."""
    record: list = []

    def build() -> Runtime:
        record.append(("build", agent_turn.STARTING.locked()))
        return Runtime(record)

    monkeypatch.setattr(agent_turn, "build_runtime", build)
    return record


def test_the_runtime_is_built_alone_and_the_turn_itself_is_not_held_back(seen):
    made: list = []

    def factory(runtime):
        made.append(Agent(seen, runtime))
        return made[-1]

    agent_turn.run_turn(Ctx(), factory, "hello")
    assert seen == [("build", True), ("run", False), "closed"]
    assert isinstance(made[0].runtime, Runtime)  # the agent got the runtime Outlast built


def test_a_factory_that_takes_no_runtime_has_its_whole_turn_run_alone(seen):
    """Such an agent builds its own runtime at its first run, so the run is what is kept alone."""
    agent_turn.run_turn(Ctx(), lambda: Agent(seen), "hello")
    assert seen == [("run", True)]


def test_a_build_that_fails_is_a_failed_turn_and_leaves_the_lock_free(monkeypatch):
    def broken():
        raise RuntimeError("Alembic upgrade failed for module 'policy': 'config'")

    monkeypatch.setattr(agent_turn, "build_runtime", broken)
    ctx = Ctx()
    with pytest.raises(RuntimeError, match="Alembic upgrade failed"):
        agent_turn.run_turn(ctx, lambda runtime: Agent([], runtime), "hello")
    assert not agent_turn.STARTING.locked()
    kind, data = ctx.events[-1]
    assert kind == "agent_turn" and data["ok"] is False and data["error_type"] == "RuntimeError"


def test_the_runtime_is_closed_when_the_turn_fails(seen):
    class Failing(Agent):
        def run(self, message: str, **options) -> Result:
            raise TimeoutError("the model did not answer")

    with pytest.raises(TimeoutError):
        agent_turn.run_turn(Ctx(), lambda runtime: Failing(seen, runtime), "hello")
    assert seen == [("build", True), "closed"]


def test_the_fallback_agent_gets_a_runtime_built_the_same_way(seen):
    ctx = Ctx()
    ctx.validation_failures = 2
    agent_turn.run_turn(
        ctx, lambda runtime: Agent(seen, runtime), "hello",
        fallback_factory=lambda runtime: Agent(seen, runtime), parse_fallback=lambda text: {"read": text},
    )
    assert seen == [("build", True), ("run", False), "closed"]


def test_another_process_cannot_build_in_the_same_openminion_home_meanwhile(tmp_path, monkeypatch):
    (tmp_path / ".openminion").mkdir()
    monkeypatch.setenv("OPENMINION_HOME", str(tmp_path))
    monkeypatch.delenv("OPENMINION_DATA_ROOT", raising=False)
    lock_file = tmp_path / ".openminion" / "outlast-start.lock"

    def other_process_gets_it() -> bool:
        return subprocess.run([sys.executable, "-c", TRY_LOCK, str(lock_file)]).returncode == 0

    with agent_turn.starting():
        assert not other_process_gets_it()
    assert other_process_gets_it()


def test_no_home_folder_means_no_lock_file_and_no_error(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENMINION_HOME", str(tmp_path / "not-there"))
    monkeypatch.delenv("OPENMINION_DATA_ROOT", raising=False)
    with agent_turn.starting():
        assert agent_turn.STARTING.locked()
    assert not (tmp_path / "not-there").exists()


def test_with_no_home_set_the_lock_is_in_the_current_folder_and_never_in_the_users_own(tmp_path, monkeypatch):
    """OpenMinion keeps its data in <current folder>/.openminion when OPENMINION_HOME is not
    set. The lock belongs beside that data; the user's own ~/.openminion is not ours to write in."""
    work, own = tmp_path / "project", tmp_path / "home"
    (work / ".openminion").mkdir(parents=True)
    (own / ".openminion").mkdir(parents=True)
    monkeypatch.delenv("OPENMINION_HOME", raising=False)
    monkeypatch.delenv("OPENMINION_DATA_ROOT", raising=False)
    monkeypatch.setenv("HOME", str(own))
    monkeypatch.chdir(work)
    assert agent_turn.data_folder() == work.resolve() / ".openminion"
    with agent_turn.starting():
        assert (work / ".openminion" / "outlast-start.lock").is_file()
    assert not (own / ".openminion" / "outlast-start.lock").exists()


def test_a_data_root_set_by_hand_is_where_the_lock_goes(tmp_path, monkeypatch):
    (tmp_path / "data").mkdir()
    monkeypatch.setenv("OPENMINION_HOME", str(tmp_path))
    monkeypatch.setenv("OPENMINION_DATA_ROOT", str(tmp_path / "data"))
    assert agent_turn.data_folder() == (tmp_path / "data").resolve()
    with agent_turn.starting():
        assert (tmp_path / "data" / "outlast-start.lock").is_file()
