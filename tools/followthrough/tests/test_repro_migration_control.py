"""The #1223 repro's control must keep start-ups apart: one lock from the build to the end of the first turn.

The repro itself needs a real runtime and takes minutes; here the runtime is a stub that records how many
start-ups (build plus first turn) overlap, so the check runs in milliseconds and needs no model.
"""

import importlib.util
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "repro" / "concurrent-first-turns-race-on-migrations" / "repro.py"


def load_repro():
    spec = importlib.util.spec_from_file_location("repro_migrations_race", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    saved = list(sys.path)
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path[:] = saved
    return module


class Overlap:
    def __init__(self) -> None:
        self.live = self.peak = 0
        self.lock = threading.Lock()

    def enter(self) -> None:
        with self.lock:
            self.live += 1
            self.peak = max(self.peak, self.live)

    def leave(self) -> None:
        with self.lock:
            self.live -= 1


def stub_runtime(module, monkeypatch) -> Overlap:
    seen = Overlap()

    class Runtime:
        @classmethod
        def from_config_path(cls, path, logging_mode):
            seen.enter()
            time.sleep(0.02)
            return cls()

        def close(self) -> None:
            pass

    class Agent:
        def __init__(self, runtime, name) -> None:
            pass

        def run(self, prompt, session_id, timeout_seconds):
            time.sleep(0.05)
            seen.leave()
            return type("Result", (), {"run_state": "completed"})()

    class Fake:
        base_url = "http://127.0.0.1:9"

        def __init__(self, reply) -> None:
            pass

        def close(self) -> None:
            pass

    @contextmanager
    def home(base_url):
        yield Path("unused")

    monkeypatch.setattr(module, "APIRuntime", Runtime)
    monkeypatch.setattr(module, "Agent", Agent)
    monkeypatch.setattr(module, "FakeMessages", Fake)
    monkeypatch.setattr(module, "Home", home)
    return seen


def test_control_runs_each_build_and_first_turn_alone(monkeypatch):
    module = load_repro()
    seen = stub_runtime(module, monkeypatch)
    assert module.many_runtimes(sequential=True) == {"completed": module.WORKERS}
    assert seen.peak == 1


def test_the_raced_case_still_starts_everything_at_once(monkeypatch):
    module = load_repro()
    seen = stub_runtime(module, monkeypatch)
    assert module.many_runtimes(sequential=False) == {"completed": module.WORKERS}
    assert seen.peak > 1
