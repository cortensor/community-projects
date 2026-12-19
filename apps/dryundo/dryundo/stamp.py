"""Real OpenMinion echo turns used to mint session_id, run_id, and thread_id.

Echo does not call tools and is not a reasoning model. The ids are real SDK
ids. The migration proof does not depend on the echo text.
"""

from __future__ import annotations

import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

_SAFE_META = (
    "respond_kind",
    "model",
    "provider",
    "tool_calls_count",
    "turn_duration_ms",
    "execution_id",
    "invocation_id",
    "request_id",
)


class EchoStamp:
    def __init__(self, home: Path) -> None:
        self.home = Path(home)
        self.config_path: Path | None = None
        self._lock = threading.Lock()
        self._agents: dict[str, Any] = {}
        self._turns: dict[str, int] = {}
        self.error: str | None = None

    def ensure_config(self) -> Path:
        if self.config_path and self.config_path.is_file():
            return self.config_path
        self.home.mkdir(parents=True, exist_ok=True)
        env = dict(**{key: value for key, value in __import__("os").environ.items()})
        env["OPENMINION_HOME"] = str(self.home)
        completed = subprocess.run(
            [sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"],
            env=env,
            check=False,
            capture_output=True,
            text=True,
        )
        config = self.home / ".openminion" / "agents.json"
        if not config.is_file():
            detail = (completed.stderr or completed.stdout or "").strip()
            raise RuntimeError(detail or "openminion config init did not write agents.json")
        self.config_path = config
        return config

    def turn(self, session_id: str, message: str) -> dict[str, Any]:
        with self._lock:
            try:
                config = self.ensure_config()
                from openminion import Agent

                agent = self._agents.get(session_id)
                resume = False
                if agent is None:
                    agent = Agent(
                        name="dryundo-echo",
                        instructions=(
                            "You are a session stamp for DryUndo. "
                            "Repeat the operator note. Do not invent database results."
                        ),
                        config_path=str(config),
                        session_id=session_id,
                    )
                    self._agents[session_id] = agent
                else:
                    resume = self._turns.get(session_id, 0) > 0
                result = agent.run(
                    message,
                    session_id=session_id,
                    resume=resume,
                    timeout_seconds=30,
                )
                self._turns[session_id] = self._turns.get(session_id, 0) + 1
                metadata = {
                    key: result.metadata.get(key)
                    for key in _SAFE_META
                    if result.metadata.get(key) is not None
                }
                self.error = None
                return {
                    "ok": True,
                    "text": result.text,
                    "run_id": result.run_id,
                    "session_id": result.session_id or session_id,
                    "thread_id": result.thread_id,
                    "run_state": result.run_state,
                    "provider": metadata.get("provider") or "echo",
                    "model": metadata.get("model"),
                    "metadata": metadata,
                    "tool_calls_count": metadata.get("tool_calls_count"),
                }
            except Exception as exc:  # noqa: BLE001 — surface the SDK failure, keep the demo alive
                self.error = f"{type(exc).__name__}: {exc}"
                return {"ok": False, "error": self.error}

    def close(self) -> None:
        with self._lock:
            for agent in self._agents.values():
                try:
                    agent.close()
                except Exception:
                    pass
            self._agents.clear()
