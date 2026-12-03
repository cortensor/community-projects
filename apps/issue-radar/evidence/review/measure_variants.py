#!/usr/bin/env python3
"""The measurements behind the 2026-12-03 re-scoping of P02, P03, P07 and P08.

Each block prints what the SDK actually did, so a reader can check the claims in
`docs/BUILDING_BLOCKS_TESTED.md` without trusting them. Run from the repository root:

    PYTHONPATH=src:probes python evidence/review/measure_variants.py

No network, no model: every provider call is served by `probes/mock_provider.py`.
"""
from __future__ import annotations

import importlib.metadata as md
import json
import tempfile
from pathlib import Path
from typing import Any

from mock_provider import MockProvider
from openminion import APIRuntime, Agent, tool

BASE: dict[str, Any] = {
    "providers": {
        "openai": {
            "model": "probe-model",
            "base_url": "http://127.0.0.1:9/v1",
            "api_key": "probe",
            "timeout_seconds": 5,
        }
    },
    "agents": {"default": {"provider": "openai", "default_channel": "console"}},
    "runtime": {"log_level": "ERROR", "memory_enabled": False},
}


def config(root: Path, base_url: str, *, channel: bool = True) -> str:
    payload = json.loads(json.dumps(BASE))
    payload["providers"]["openai"]["base_url"] = base_url
    if not channel:
        payload["agents"]["default"].pop("default_channel", None)
    path = root / "agents.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return str(path)


def turn(cfg: str, data_root: Path, session: str) -> str:
    runtime = APIRuntime.from_config_path(cfg, data_root=str(data_root))
    try:
        with Agent(runtime=runtime, agent_id="default", instructions="reply ok", session_id=session) as agent:
            result = agent.run("hi", timeout_seconds=30)
        return "OK:" + str(getattr(result, "text", ""))[:60]
    except Exception as exc:  # noqa: BLE001
        return f"{type(exc).__name__}: {exc}"[:150]
    finally:
        runtime.close()


def p02_p03() -> None:
    print("\n== P02 / P03: the channel gate and the session it binds ==")
    with MockProvider() as mock:
        root = Path(tempfile.mkdtemp(prefix="p02-"))
        print("P02 turn without default_channel ->", turn(config(root, mock.base_url, channel=False), root / "data", "p02"))
    with MockProvider() as mock:
        root = Path(tempfile.mkdtemp(prefix="p03-"))
        first = turn(config(root, mock.base_url, channel=False), root / "data", "poisoned")
        second = turn(config(root, mock.base_url, channel=True), root / "data", "poisoned")
        print("P03 first  ->", first)
        print("P03 second ->", second)


def p07_p10() -> None:
    print("\n== P07 / P10: which task_update shapes cost a tool call ==")
    called: list[str] = []

    @tool(name="echo_tool", min_scope="READ_ONLY", idempotent=True)
    def echo_tool(value: str) -> str:
        """echo"""
        called.append(value)
        return value

    variants = {
        "none": {},
        "start-only": {"operation": "start"},
        "valid": {
            "operation": "start",
            "expected_revision": 0,
            "user_quote": "hello",
            "objective": "echo hello",
            "set_conditions": [{"key": "goal", "quote": "hello"}],
        },
        "mismatched-quote": {"operation": "start", "expected_revision": 0, "user_quote": "other"},
    }
    for name, task_update in variants.items():
        called.clear()
        root = Path(tempfile.mkdtemp(prefix=f"tu-{name}-"))
        args: dict[str, Any] = {"value": "hello"}
        if task_update:
            args["task_update"] = task_update
        with MockProvider(
            responses=[
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call-1",
                            "type": "function",
                            "function": {"name": "echo_tool", "arguments": json.dumps(args)},
                        }
                    ],
                },
                {"role": "assistant", "content": "done"},
            ]
        ) as mock:
            cfg = config(root, mock.base_url)
            runtime = APIRuntime.from_config_path(cfg, data_root=str(root / "data"))
            try:
                with Agent(runtime=runtime, agent_id="default", instructions="call echo_tool", tools=[echo_tool], session_id="p07") as agent:
                    agent.run("hello", timeout_seconds=30)
            except Exception:  # noqa: BLE001
                pass
            finally:
                runtime.close()
        print(f"  task_update={name:16} tool ran: {bool(called)}")

    # declaring the runtime key
    @tool(name="declared_tool", min_scope="READ_ONLY", idempotent=True)
    def declared_tool(value: str, task_update: dict[str, Any] | None = None) -> str:
        """declared"""
        return value

    with MockProvider() as mock:
        root = Path(tempfile.mkdtemp(prefix="declared-"))
        cfg = config(root, mock.base_url)
        runtime = APIRuntime.from_config_path(cfg, data_root=str(root / "data"))
        try:
            with Agent(runtime=runtime, agent_id="default", instructions="x", tools=[declared_tool], session_id="d") as agent:
                result = agent.run("hello", timeout_seconds=30)
            print("  tool declares task_update ->", str(getattr(result, "text", ""))[:120])
        finally:
            runtime.close()


def p08() -> None:
    print("\n== P08: which tools each request carries with forced_tools ==")

    @tool(name="alpha_tool", min_scope="READ_ONLY", idempotent=True)
    def alpha(text: str) -> str:
        """alpha"""
        return text

    @tool(name="beta_tool", min_scope="READ_ONLY", idempotent=True)
    def beta(text: str) -> str:
        """beta"""
        return text

    for forced in (True, False):
        root = Path(tempfile.mkdtemp(prefix="p08-"))
        with MockProvider(
            responses=[
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {"id": "call-1", "type": "function", "function": {"name": "alpha_tool", "arguments": json.dumps({"text": "one"})}}
                    ],
                },
                {"role": "assistant", "content": "done"},
            ]
        ) as mock:
            cfg = config(root, mock.base_url)
            runtime = APIRuntime.from_config_path(cfg, data_root=str(root / "data"))
            try:
                kwargs = {"forced_tools": ["alpha_tool"]} if forced else {}
                with Agent(runtime=runtime, agent_id="default", instructions="x", tools=[alpha, beta], session_id="p08", **kwargs) as agent:
                    agent.run("use alpha", timeout_seconds=30)
            finally:
                runtime.close()
            per_call = [[t["function"]["name"] for t in req.get("tools", [])] for req in mock.requests]
        print(f"  forced={forced!s:5} tools per request: {per_call}")


if __name__ == "__main__":
    print("openminion", md.version("openminion"))
    p02_p03()
    p07_p10()
    p08()
