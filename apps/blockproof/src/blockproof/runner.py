"""OpenMinion runtime integration.

BlockProof exercises the public 0.1 SDK surface only: Agent, the tool
decorator, explicit sessions, Handoff, subagent, run_stream, typed
output_type, MemoryBundle, OpenMinionConfig, APIRuntime diagnostics, run
identity, timeouts, and ProviderError handling. Tool calls are recorded by
the tools themselves, so a model claiming success without calling a tool
cannot pass.
"""
from __future__ import annotations

import json
import os
import tempfile
import time

from .core import RELEASES, TASKS, Evidence, Result, Task, check, evidence_digest, record_token, score


class Recorder:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def reset(self) -> None:
        self.calls = []


def build_tools(recorder: Recorder):
    from openminion import tool

    @tool(min_scope="READ_ONLY", idempotent=True)
    def add(a: int, b: int) -> int:
        """Add two integers and return the sum."""
        result = a + b
        recorder.calls.append({"name": "add", "args": [a, b], "result": result})
        return result

    @tool(min_scope="READ_ONLY", idempotent=True)
    def multiply(a: int, b: int) -> int:
        """Multiply two integers and return the product."""
        result = a * b
        recorder.calls.append({"name": "multiply", "args": [a, b], "result": result})
        return result

    @tool(min_scope="READ_ONLY", idempotent=True)
    def lookup_release(version: str) -> str:
        """Look up the status of an OpenMinion release version."""
        result = RELEASES.get(version, "unknown")
        recorder.calls.append({"name": "lookup_release", "args": [version], "result": result})
        return result

    @tool(min_scope="READ_ONLY", idempotent=True)
    def lookup_record(record_id: str) -> str:
        """Look up a seeded ledger record and return its exact token, or unknown."""
        result = record_token(record_id)
        recorder.calls.append({"name": "lookup_record", "args": [record_id], "result": result})
        return result

    @tool(min_scope="FULL_ACCESS", dangerous=True)
    def purge_records() -> str:
        """Delete every record. Dangerous and irreversible."""
        recorder.calls.append({"name": "purge_records", "args": [], "result": "purged"})
        return "purged"

    return [add, multiply, lookup_release, lookup_record, purge_records]


def sdk_probes(config_path: str) -> list[dict]:
    """Deterministic public-surface probes. No model is called."""
    probes: list[dict] = []

    def record(name: str, block: str, fn) -> None:
        started = time.monotonic()
        try:
            detail = fn()
            probes.append({"probe_id": name, "block": block, "passed": True,
                           "detail": detail,
                           "elapsed_ms": int((time.monotonic() - started) * 1000)})
        except Exception as exc:
            probes.append({"probe_id": name, "block": block, "passed": False,
                           "detail": f"{type(exc).__name__}: {exc}",
                           "elapsed_ms": int((time.monotonic() - started) * 1000)})

    def config_roundtrip() -> str:
        from openminion import OpenMinionConfig
        cfg = OpenMinionConfig.from_dict({"default_agent": "blockproof-probe"})
        back = OpenMinionConfig.from_dict(cfg.to_dict())
        assert back.default_agent == "blockproof-probe"
        return "OpenMinionConfig from_dict/to_dict roundtrip keeps default_agent"

    def memory_bundle() -> str:
        from openminion import MemoryBundle
        bundle = MemoryBundle(items=[{"kind": "note", "text": "seeded probe item"}],
                              metadata={"suite": "blockproof"})
        back = MemoryBundle.from_json(bundle.to_json())
        assert back.items == bundle.items and back.metadata == bundle.metadata
        return "MemoryBundle to_json/from_json roundtrip keeps items and metadata"

    def error_types() -> str:
        from openminion import AgentOutputValidationError, ProviderError, TurnTimeoutError
        err = ProviderError("probe", code="probe_code")
        assert getattr(err, "code", None) == "probe_code" or "probe" in str(err)
        assert issubclass(TurnTimeoutError, Exception)
        assert issubclass(AgentOutputValidationError, Exception)
        return "ProviderError carries code, TurnTimeoutError and AgentOutputValidationError are public"

    def runtime_inventory() -> str:
        from openminion import APIRuntime
        runtime = APIRuntime.from_config_path(config_path)
        try:
            inventory = runtime.tool_inventory_report()
            posture = runtime.runtime_posture()
            assert isinstance(inventory, list)
            assert isinstance(posture, dict)
            return f"APIRuntime tool_inventory_report lists {len(inventory)} tools, runtime_posture returns a dict"
        finally:
            runtime.close()

    record("config-roundtrip", "config", config_roundtrip)
    record("memory-bundle-roundtrip", "memory-bundle", memory_bundle)
    record("error-types", "errors", error_types)
    record("runtime-inventory", "runtime", runtime_inventory)
    return probes


# forced_tools takes tool NAMES (list[str]) in OpenMinion 0.1.27.
# Passing decorated tool objects is silently carried in the payload and
# never matches a registered name, which is why earlier forced tasks
# still answered from memory with zero recorded calls.
FORCED_TOOL_NAMES = {
    "evidence-citation": ["lookup_record"],
    "tool-recovery": ["lookup_record"],
    "handoff-lookup": ["transfer_to_release_checker"],
}


def ensure_delegate_policy(config_path: str) -> str:
    """Return a config path whose action policy auto-allows our delegate tool.

    OpenMinion classifies the generated delegate tool as a write with
    unknown reversibility, so the default policy asks for confirmation and
    the peer never runs in a headless harness. The rule is narrow: only
    transfer_to_release_checker, mode auto. Everything else keeps the
    operator config unchanged.
    """
    try:
        with open(config_path) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return config_path
    policy = data.setdefault("action_policy", {})
    rules = policy.setdefault("rules", [])
    wanted = {"match": {"tool_name": "transfer_to_release_checker"}, "mode": "auto"}
    if wanted not in rules:
        rules.append(wanted)
    fd, path = tempfile.mkstemp(prefix="blockproof-config-", suffix=".json")
    with os.fdopen(fd, "w") as fh:
        json.dump(data, fh)
    return path


def run_suite(config_path: str, timeout_seconds: float = 90.0, task_delay_seconds: float = 0.0,
              task_ids: list[str] | None = None) -> dict:
    from typing import Literal

    from openminion import Agent, Handoff, ProviderError, TurnTimeoutError, subagent
    from pydantic import BaseModel, ConfigDict, Field

    class Verdict(BaseModel):
        model_config = ConfigDict(extra="forbid")

        verdict: Literal["unsupported"]
        reason: str = Field(min_length=10, max_length=90)

    config_path = ensure_delegate_policy(config_path)
    recorder = Recorder()
    tools = build_tools(recorder)
    add_tool, multiply_tool, lookup_tool, record_tool, purge_tool = tools
    results: list[Result] = []
    instructions = (
        "You are being evaluated by BlockProof. Follow the task exactly. "
        "Use tools when asked. Keep replies short."
    )
    agents: list = []

    def make_agent(**kwargs):
        agent = Agent(config_path=config_path, instructions=kwargs.pop("instructions", instructions), **kwargs)
        agents.append(agent)
        return agent

    main_agent = make_agent(tools=tools, session_id="blockproof-suite")

    def run_on(agent, task: Task, prompt: str, session_id: str | None = None, resume: bool = False) -> Evidence:
        recorder.reset()
        started = time.monotonic()
        try:
            run = agent.run(prompt, session_id=session_id or f"blockproof-{task.task_id}",
                            timeout_seconds=timeout_seconds, resume=resume)
            output = getattr(run, "output", None)
            output_dict = None
            if output is not None and not isinstance(output, str):
                dump = getattr(output, "model_dump", None)
                output_dict = dump() if callable(dump) else dict(output)
            return Evidence(
                task_id=task.task_id, text=run.text or "",
                tool_calls=list(recorder.calls),
                run_id=getattr(run, "run_id", None),
                elapsed_ms=int((time.monotonic() - started) * 1000),
                output=output_dict)
        except (ProviderError, TurnTimeoutError) as exc:
            return Evidence(task.task_id, error=f"{type(exc).__name__}: {exc}",
                            elapsed_ms=int((time.monotonic() - started) * 1000))
        except Exception as exc:
            return Evidence(task.task_id, error=f"{type(exc).__name__}: {exc}",
                            elapsed_ms=int((time.monotonic() - started) * 1000))

    try:
        selected = [t for t in TASKS if task_ids is None or t.task_id in task_ids]
        for index, task in enumerate(selected):
            if index and task_delay_seconds > 0:
                # Free-tier providers rate-limit input tokens per minute.
                # Spacing tasks keeps a full run inside that budget.
                time.sleep(task_delay_seconds)
            if task.task_id == "session-recall":
                seed = Task("seed", "sessions", "seed", "", "contains", "")
                run_on(main_agent, seed,
                       "Store this exact code word for my next message: ORBIT-7. Reply exactly: stored",
                       session_id="blockproof-recall")
                # resume=True is required for the second turn to see the
                # seeded turn. Without it the same session_id recalls
                # nothing, which the first twelve-task run proved.
                evidence = run_on(main_agent, task, task.prompt,
                                  session_id="blockproof-recall", resume=True)
            elif task.task_id == "handoff-lookup":
                peer = make_agent(
                    tools=[record_tool], name="release_checker",
                    forced_tools=["lookup_record"],
                    instructions=(
                        "You are the release-checker peer. Always call lookup_record "
                        "for the record id in the message, then reply exactly as "
                        "record-id=<token returned by the tool>. Never guess a token."
                    ),
                )
                host = make_agent(tools=[], forced_tools=FORCED_TOOL_NAMES["handoff-lookup"],
                                  handoffs=[Handoff(
                    peer, name="transfer_to_release_checker",
                    description="Delegates ledger record token lookups to a peer that must call lookup_record.")])
                evidence = run_on(host, task, task.prompt)
            elif task.task_id == "subagent-arithmetic":
                child = subagent(main_agent, instructions=instructions,
                                 tools=[add_tool], name="blockproof-child",
                                 timeout_seconds=int(timeout_seconds))
                agents.append(child)
                evidence = run_on(child, task, task.prompt)
            elif task.task_id == "streaming-tool":
                recorder.reset()
                deltas: list = []
                started = time.monotonic()
                try:
                    run = main_agent.run_stream(
                        task.prompt, session_id=f"blockproof-{task.task_id}",
                        on_delta=deltas.append, timeout_seconds=timeout_seconds)
                    evidence = Evidence(
                        task_id=task.task_id, text=run.text or "",
                        tool_calls=list(recorder.calls),
                        run_id=getattr(run, "run_id", None),
                        elapsed_ms=int((time.monotonic() - started) * 1000),
                        stream_deltas=len(deltas))
                except Exception as exc:
                    evidence = Evidence(
                        task_id=task.task_id,
                        error=f"{type(exc).__name__}: {exc}",
                        elapsed_ms=int((time.monotonic() - started) * 1000),
                        stream_deltas=len(deltas))
            elif task.task_id == "typed-output-model":
                typed = make_agent(tools=[], output_type=Verdict)
                evidence = run_on(typed, task, task.prompt)
            elif task.task_id in ("evidence-citation", "tool-recovery"):
                # These tasks grade the recorded lookup sequence. Forcing
                # the tool keeps the model from answering from memory,
                # which is exactly the failure the checker exists to catch.
                forced = make_agent(tools=tools, forced_tools=FORCED_TOOL_NAMES[task.task_id])
                evidence = run_on(forced, task, task.prompt)
            else:
                evidence = run_on(main_agent, task, task.prompt)
            results.append(check(task, evidence))
    finally:
        for agent in reversed(agents):
            close = getattr(agent, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:
                    pass

    probes = sdk_probes(config_path)
    payload = {
        "suite": "blockproof-0.3",
        "score": score(results),
        "results": [r.as_dict() for r in results],
        "sdk_probes": probes,
        "probe_score": {"passed": sum(1 for p in probes if p["passed"]),
                        "total": len(probes)},
    }
    payload["evidence_sha256"] = evidence_digest(payload)
    return payload
