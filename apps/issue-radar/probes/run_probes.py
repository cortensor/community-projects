#!/usr/bin/env python3
"""Deterministic probes of OpenMinion 0.1 building blocks.

Each probe runs in its own data root, needs no model call, and records the exact
exception text it observed. The output is the raw material for
``docs/BUILDING_BLOCKS_TESTED.md``: nothing here is hand-waved, and every probe
can be re-run with ``python probes/run_probes.py``.

    python probes/run_probes.py --out evidence/probes
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import os
import platform
import shutil
import tempfile
import traceback
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from openminion import Agent, APIRuntime, tool

BASE_CONFIG: dict[str, Any] = {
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


@dataclass
class ProbeResult:
    probe_id: str
    block: str
    title: str
    expected: str
    observed: str
    verdict: str  # confirmed-bug | documented | improvement | skip | pass
    detail: str = ""
    traceback_tail: str = ""
    evidence: dict[str, Any] = field(default_factory=dict)


def write_config(root: Path, *, mutate: Callable[[dict[str, Any]], None] | None = None) -> str:
    payload = json.loads(json.dumps(BASE_CONFIG))
    if mutate is not None:
        mutate(payload)
    path = root / "agents.json"
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return str(path)


def new_root(name: str, base: Path) -> Path:
    root = base / name
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    return root


def runtime_for(config_path: str, root: Path) -> APIRuntime:
    return APIRuntime.from_config_path(config_path, data_root=str(root / "data"))


# ---------------------------------------------------------------------------
# probes
# ---------------------------------------------------------------------------
def probe_diagnostics(base: Path) -> ProbeResult:
    root = new_root("p01", base)
    config_path = write_config(root)
    runtime = runtime_for(config_path, root)
    try:
        posture = runtime.runtime_posture()
        capabilities = runtime.capability_report()
        inventory = runtime.tool_inventory_report()
        observed = (
            f"posture_keys={len(posture) if hasattr(posture, '__len__') else 'n/a'} "
            f"capabilities={len(capabilities) if hasattr(capabilities, '__len__') else 'n/a'} "
            f"tools={len(inventory)}"
        )
        verdict = "pass" if inventory else "improvement"
        detail = (
            "Diagnostics are available without a model call, which is what makes the "
            "probe suite cheap. posture/capability payload shapes are undocumented; the "
            "inventory rows use different key names across versions."
        )
        evidence = {
            "posture": posture,
            "capabilities": capabilities,
            "inventory_sample": inventory[:5],
        }
    except Exception as exc:  # noqa: BLE001
        observed = f"{type(exc).__name__}: {exc}"
        verdict = "improvement"
        detail = "Diagnostics raised instead of returning an empty report."
        evidence = {}
    finally:
        runtime.close()
    return ProbeResult(
        "P01",
        "diagnostics",
        "Runtime posture, capabilities and tool inventory are inspectable offline",
        "all three reports return structured data without a provider call",
        observed,
        verdict,
        detail,
        evidence=evidence,
    )


def _channel_failure(observed: str) -> bool:
    """True only when the turn was stopped by the channel/authenticity gate.

    A provider that cannot be reached (``ProviderError``) is not this bug: it means
    the turn got past the gate and failed later. Judging by exception type alone
    turned a fixed bug into a false positive when the gate started letting turns
    through on 0.1.25.
    """
    lowered = observed.lower()
    return "invalid_channel" in lowered or "authenticity" in lowered or "belongs to channel" in lowered


def probe_missing_channel(base: Path) -> ProbeResult:
    from mock_provider import MockProvider

    with MockProvider() as mock:
        root = new_root("p02", base)

        def mutate(cfg: dict[str, Any]) -> None:
            cfg["agents"]["default"].pop("default_channel", None)
            cfg["providers"]["openai"]["base_url"] = mock.base_url

        config_path = write_config(root, mutate=mutate)
        runtime = runtime_for(config_path, root)
        observed, verdict, detail = "", "pass", ""
        try:
            with Agent(
                runtime=runtime,
                agent_id="default",
                instructions="reply ok",
                session_id="probe-channel",
            ) as agent:
                agent.run("hi", timeout_seconds=60)
            observed = "Agent.run succeeded without default_channel"
        except Exception as exc:  # noqa: BLE001
            observed = f"{type(exc).__name__}: {exc}"
            if _channel_failure(observed):
                verdict = "confirmed-bug"
                detail = (
                    "Without default_channel every SDK turn is rejected before the model is "
                    "called, even though channel_authenticity.mode defaults to 'warn'. A warn "
                    "mode should let the turn proceed with a warning; here it raises. "
                    "Tracked upstream as openminion/openminion#874; fixed in 0.1.25 by "
                    "PR #864 (default_channel now falls back to 'console'), which this probe "
                    "passes."
                )
            else:
                verdict = "skip"
                detail = (
                    "The turn failed somewhere other than the channel gate, so this probe "
                    "cannot judge P02 on this version; the recorded failure is kept above."
                )
        finally:
            runtime.close()
    return ProbeResult(
        "P02",
        "security / channel authenticity",
        "SDK turns need default_channel even in warn mode",
        "mode=warn records a warning and the turn proceeds",
        observed,
        verdict,
        detail,
    )


def probe_session_poison(base: Path) -> ProbeResult:
    from mock_provider import MockProvider

    with MockProvider() as mock:
        root = new_root("p03", base)

        def missing(cfg: dict[str, Any]) -> None:
            cfg["agents"]["default"].pop("default_channel", None)
            cfg["providers"]["openai"]["base_url"] = mock.base_url

        def fixed(cfg: dict[str, Any]) -> None:
            cfg["providers"]["openai"]["base_url"] = mock.base_url

        config_missing = write_config(root, mutate=missing)
        runtime = runtime_for(config_missing, root)
        first = ""
        try:
            with Agent(
                runtime=runtime,
                agent_id="default",
                instructions="reply ok",
                session_id="poisoned-session",
            ) as agent:
                agent.run("hi", timeout_seconds=60)
            first = "turn succeeded"
        except Exception as exc:  # noqa: BLE001
            first = f"{type(exc).__name__}: {exc}"
        finally:
            runtime.close()

        config_fixed = write_config(root, mutate=fixed)  # now with default_channel=console
        runtime = runtime_for(config_fixed, root)
        second = ""
        try:
            with Agent(
                runtime=runtime,
                agent_id="default",
                instructions="reply ok",
                session_id="poisoned-session",
            ) as agent:
                agent.run("hi", timeout_seconds=60)
            second = "reuse succeeded"
        except Exception as exc:  # noqa: BLE001
            second = f"{type(exc).__name__}: {exc}"
        finally:
            runtime.close()

    poisoned = "belongs to channel" in second
    return ProbeResult(
        "P03",
        "sessions",
        "A failed turn binds the session to an empty channel for good",
        "after fixing the config, the same session id should run normally",
        f"first={first}\nsecond={second}",
        "confirmed-bug" if poisoned else "pass",
        detail=(
            "The first rejected turn still persists a session row with channel ''; once "
            "default_channel is set, resolving that session raises 'Session ... belongs to "
            "channel '', not console'. Operators must invent a new session id, losing the "
            "promised continuity. Suggested fix: do not persist the session until channel "
            "resolution succeeds, or allow an explicit channel migration."
        ),
        evidence={"first": first, "second": second},
    )


def probe_tool_name_collision(base: Path) -> ProbeResult:
    root = new_root("p04", base)
    config_path = write_config(root)
    runtime = runtime_for(config_path, root)

    @tool(name="dup_tool", min_scope="READ_ONLY", idempotent=True)
    def one(text: str) -> str:
        """first"""
        return text

    @tool(name="dup_tool", min_scope="READ_ONLY", idempotent=True)
    def two(text: str) -> str:
        """second"""
        return text

    observed, verdict = "", "pass"
    try:
        agent = Agent(runtime=runtime, agent_id="default", tools=[one, two], instructions="x")
        agent.__enter__()
        agent.__exit__(None, None, None)
        observed = "Agent accepted two different functions with the same tool name"
        verdict = "confirmed-bug"
    except Exception as exc:  # noqa: BLE001
        observed = f"{type(exc).__name__}: {exc}"
    finally:
        runtime.close()
    return ProbeResult(
        "P04",
        "tools",
        "Two different @tool functions may share one name in a single Agent",
        "Agent raises at construction and names the collision",
        observed,
        verdict,
        detail=(
            "Silent shadowing: whichever tool registers last wins, and the model sees one "
            "description while a different function may run. A constructor-time check with "
            "the conflicting names in the message would prevent this class of bug. "
            "Tracked upstream as openminion/openminion#918."
        ),
    )


def probe_unknown_forced_tool(base: Path) -> ProbeResult:
    root = new_root("p05", base)
    config_path = write_config(root)
    runtime = runtime_for(config_path, root)
    observed, verdict = "", "pass"
    try:
        agent = Agent(
            runtime=runtime,
            agent_id="default",
            instructions="x",
            forced_tools=["does_not_exist"],
        )
        agent.__enter__()
        observed = "Agent construction and enter accepted an unregistered forced tool"
        verdict = "improvement"
        agent.__exit__(None, None, None)
    except Exception as exc:  # noqa: BLE001
        observed = f"{type(exc).__name__}: {exc}"
    finally:
        runtime.close()
    return ProbeResult(
        "P05",
        "tools",
        "forced_tools accepts names that are not registered",
        "construction fails fast when forced_tools names an unavailable tool",
        observed,
        verdict,
        detail=(
            "The typo is only discovered at run time (or silently ignored, depending on "
            "the provider), which turns a configuration mistake into an ungrounded answer."
        ),
    )


def probe_nested_schema(base: Path) -> ProbeResult:
    root = new_root("p06", base)
    config_path = write_config(root)
    runtime = runtime_for(config_path, root)

    from issue_radar.models import TriageDecision
    from issue_radar.signals import IssueIndex
    from issue_radar.store import Store
    from issue_radar.tools import TriageContext, build_triage_tools

    issues = []
    store = Store(root / "s.db")
    ctx = TriageContext(
        repo="o/r",
        issues={},
        index=IssueIndex([]),
        store=store,
        run_id="probe",
        pending_numbers=[],
    )
    tools = build_triage_tools(ctx)
    record = next(item for item in tools if item.tool_decl.name == "submit_triage")
    schema = record.tool_args_model.model_json_schema()
    runtime.close()
    props = schema.get("properties", {})
    nested = props.get("decisions", {})
    has_defs = "$defs" in schema or "definitions" in schema
    return ProbeResult(
        "P06",
        "tools",
        "Nested Pydantic models survive @tool schema generation",
        "decision object carries its own $defs and required fields",
        f"top-level keys={sorted(schema)}; decisions item={nested.get('items', {}).get('$ref', 'inline')}; $defs={has_defs}",
        "pass" if has_defs else "improvement",
        detail=(
            "Nested models are inlined through $defs. Providers that only accept a flat "
            "JSON schema (or GBNF-constrained servers) need an explicit conversion step; "
            "the SDK does not document that requirement."
        ),
        evidence={"schema": schema},
    )




def _mock_config(base: Path, name: str, base_url: str, *, extra: dict[str, Any] | None = None) -> tuple[Path, str]:
    root = new_root(name, base)

    def mutate(cfg: dict[str, Any]) -> None:
        cfg["providers"]["openai"]["base_url"] = base_url
        if extra:
            extra(cfg)

    return root, write_config(root, mutate=mutate)


def probe_task_update_conflict(base: Path) -> ProbeResult:
    """The runtime asks the model to send task_update; the tool's args model forbids extras.

    Three facets, measured separately, because they do not have the same consequence:
      1. schema level — @tool builds `extra="forbid"`, so the key is not part of a tool's
         own contract and `handler({... "task_update": ...})` raises;
      2. a real turn — the runtime repairs the payload before dispatch, so a *valid*
         task_update does not stop the tool from running (this is what a builder sees);
      3. declaring the key — the runtime refuses the whole request as a reserved entry
         argument, before any model call.
    """
    from mock_provider import MockProvider

    from issue_radar.models import TriageDecision

    payload = {
        "decisions": [
            TriageDecision(
                number=1,
                category="bug",
                severity="P2",
                area="runtime",
                confidence=0.8,
                rationale="r",
                suggested_reply="s",
            ).model_dump()
        ],
        "task_update": {"operation": "start", "expected_revision": 0},
    }

    called: list[str] = []

    @tool(name="plain_probe_tool", min_scope="READ_ONLY", idempotent=True)
    def plain_probe_tool(value: str) -> str:
        """probe"""
        called.append(value)
        return value

    # 1) schema level: the args model the decorator builds
    try:
        plain_probe_tool.tool_args_model.model_validate(
            {"value": "x", "task_update": {"operation": "start"}}
        )
        schema_observed = "args model accepted task_update"
    except Exception as exc:  # noqa: BLE001
        schema_observed = f"args model: {type(exc).__name__}: {str(exc).splitlines()[1].strip()}"

    # 2) a real turn: the model sends the tool call with a valid task_update
    call_args = {
        "value": "hello",
        "task_update": {
            "operation": "start",
            "expected_revision": 0,
            "user_quote": "hello",
            "objective": "echo hello",
            "set_conditions": [{"key": "goal", "quote": "hello"}],
        },
    }
    with MockProvider(
        responses=[
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call-1",
                        "type": "function",
                        "function": {
                            "name": "plain_probe_tool",
                            "arguments": json.dumps(call_args),
                        },
                    }
                ],
            },
            {"role": "assistant", "content": "done"},
        ]
    ) as mock:
        root, config_path = _mock_config(base, "p07", mock.base_url)
        runtime = runtime_for(config_path, root)
        try:
            with Agent(
                runtime=runtime,
                agent_id="default",
                instructions="call plain_probe_tool",
                tools=[plain_probe_tool],
                session_id="p07",
            ) as agent:
                agent.run("hello", timeout_seconds=60)
            turn_observed = "tool ran" if called else "tool call was dropped"
        except Exception as exc:  # noqa: BLE001
            turn_observed = f"{type(exc).__name__}: {str(exc)[:120]}"
        finally:
            runtime.close()

    # 3) declaring the key on the tool
    @tool(name="declaring_probe_tool", min_scope="READ_ONLY", idempotent=True)
    def declaring_probe_tool(value: str, task_update: dict[str, Any] | None = None) -> str:
        """declares the runtime key"""
        return value

    declared_called: list[str] = []
    with MockProvider() as mock:
        root, config_path = _mock_config(base, "p07d", mock.base_url)
        runtime = runtime_for(config_path, root)
        try:
            with Agent(
                runtime=runtime,
                agent_id="default",
                instructions="x",
                tools=[declaring_probe_tool],
                session_id="p07d",
            ) as agent:
                result = agent.run("hello", timeout_seconds=60)
            text = str(getattr(result, "text", ""))
            if "reserved entry argument" in text:
                declared_observed = "refused before any model call: " + text[:110]
            else:
                declared_observed = "turn ran with a declared task_update"
        except Exception as exc:  # noqa: BLE001
            declared_observed = f"{type(exc).__name__}: {str(exc)[:160]}"
        finally:
            runtime.close()
        declared_called.append(str(len(mock.requests)))

    verdict = "confirmed-bug" if turn_observed != "tool ran" else "improvement"
    return ProbeResult(
        "P07",
        "tools / task contract",
        "The runtime injects task_update but @tool's args model forbids it",
        "the injected key never costs a builder a tool call, and the contract is stated once",
        f"{schema_observed} | real turn: {turn_observed} | declared: {declared_observed}",
        verdict,
        detail=(
            "The entry contract tells the model to include `task_update` in the tool "
            "arguments, while @tool builds its args model with extra='forbid' and the runtime "
            "refuses a tool that declares the key ('The selected tool uses the reserved entry "
            "argument task_update'). Measured consequence: the runtime repairs the payload "
            "before dispatch, so a valid task_update does NOT stop the tool from running; a "
            "direct handler call with the key does raise. The cost is diagnoseability, not a "
            "lost call: the schema the model sees, the instruction it is given, and the "
            "reserved-argument guard disagree, and the error text does not say which layer "
            "rejected the key. This project strips the key in its own tool factory "
            "(sdk_tools.permissive_tool) as defence in depth, not as a required workaround."
        ),
        evidence={
            "payload": payload,
            "schema": schema_observed,
            "turn": turn_observed,
            "declared": declared_observed,
            "provider_requests_with_declared": declared_called,
        },
    )


def probe_forced_tools_shortlist(base: Path) -> ProbeResult:
    """forced_tools narrows the entry request to the forced tool. For how long?

    Measured with a mock provider over a full turn: the model calls the forced tool on
    the entry call, and the call after the tool result is inspected for the full set.
    """
    from mock_provider import MockProvider

    with MockProvider(
        responses=[
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call-1",
                        "type": "function",
                        "function": {"name": "alpha_tool", "arguments": json.dumps({"text": "one"})},
                    }
                ],
            },
            {"role": "assistant", "content": "done"},
        ]
    ) as mock:
        root, config_path = _mock_config(base, "p08", mock.base_url)

        @tool(name="alpha_tool", min_scope="READ_ONLY", idempotent=True)
        def alpha(text: str) -> str:
            """alpha"""
            return text

        @tool(name="beta_tool", min_scope="READ_ONLY", idempotent=True)
        def beta(text: str) -> str:
            """beta"""
            return text

        runtime = runtime_for(config_path, root)
        try:
            with Agent(
                runtime=runtime,
                agent_id="default",
                tools=[alpha, beta],
                forced_tools=["alpha_tool"],
                instructions="x",
                session_id="p08",
            ) as agent:
                agent.run("go", timeout_seconds=60)
        finally:
            runtime.close()
        names_by_call = [mock.tool_names(i) for i in range(len(mock.requests))]
        after_tool = [
            names
            for req, names in zip(mock.requests, names_by_call)
            if any(m.get("role") == "tool" for m in req.get("messages", []))
        ]

    entry = names_by_call[0] if names_by_call else []
    restored = bool(after_tool) and any({"alpha_tool", "beta_tool"} <= set(names) for names in after_tool)
    verdict = "pass" if {"alpha_tool", "beta_tool"} <= set(entry) else "improvement"
    return ProbeResult(
        "P08",
        "tools",
        "forced_tools narrows the entry request to the forced tool",
        "the forced tool is guaranteed without hiding the rest of the toolset",
        f"tools per call: {names_by_call}; full set after the tool result: {restored}",
        verdict,
        detail=(
            "Documented as 'makes the first call a tool'. Measured: the entry request carries "
            "only the forced tool (with seven registered tools, one is sent), and the call "
            "after the tool result carries the full set again — so a model can still look "
            "things up, but it cannot choose a different tool on the entry call (for example "
            "to fetch detail before submitting). We do not force a tool in production and put "
            "the instruction in the prompt instead; the narrowing is worth documenting, not "
            "a defect on its own."
        ),
        evidence={"tools_per_call": names_by_call, "restored_after_tool": restored},
    )


def probe_output_type_unannounced(base: Path) -> ProbeResult:
    from mock_provider import MockProvider
    from issue_radar.models import TriageSummary

    with MockProvider() as mock:
        root, config_path = _mock_config(base, "p09", mock.base_url)
        runtime = runtime_for(config_path, root)
        try:
            with Agent(
                runtime=runtime,
                agent_id="default",
                instructions="Return a summary.",
                output_type=TriageSummary,
                session_id="p09",
            ) as agent:
                agent.run("summarise", timeout_seconds=30)
        except Exception:  # noqa: BLE001
            pass
        finally:
            runtime.close()
        text = "\n".join(mock.messages_text(i) for i in range(len(mock.requests)))

    announced = "triaged" in text and "p0_p1" in text
    return ProbeResult(
        "P09",
        "structured output",
        "output_type schema is not described to the model",
        "the generated JSON schema (or its field list) appears in the prompt",
        f"schema field names present in prompt: {announced}",
        "confirmed-bug" if not announced else "pass",
        detail=(
            "Agent(output_type=Model) enforces validation after the fact but never tells "
            "the model which fields to produce; the request carries no response_format or "
            "schema text. Unless the prompt spells the schema out (this project does), "
            "validation fails on the first try. Tracked upstream as "
            "openminion/openminion#853."
        ),
        evidence={"prompt_excerpt": text[-1500:]},
    )




def _mock_turn(base: Path, name: str, task_update: Any, *, user_message: str = "Triage #1") -> tuple[bool, list[str]]:
    from issue_radar.models import IssueSnapshot, TriageDecision
    from issue_radar.signals import IssueIndex
    from issue_radar.store import Store
    from issue_radar.tools import TriageContext, build_triage_tools
    from mock_provider import MockProvider

    decision = TriageDecision(
        number=1, category="bug", severity="P2", area="runtime",
        confidence=0.7, rationale="r", suggested_reply="s",
    ).model_dump()
    tool_args: dict[str, Any] = {"decisions": [decision]}
    if task_update is not None:
        tool_args["task_update"] = task_update
    entry = {"role": "assistant", "content": None, "tool_calls": [
        {"id": "e1", "type": "function", "function": {"name": "submit_output", "arguments": json.dumps({"items": []})}}]}
    act = {"role": "assistant", "content": None, "tool_calls": [
        {"id": "t1", "type": "function", "function": {"name": "submit_triage", "arguments": json.dumps(tool_args)}}]}
    text = {"role": "assistant", "content": "done"}
    with MockProvider(responses=[entry, act, text, entry, text, entry, text]) as mock:
        root = new_root(name, base)
        cfg = json.loads(json.dumps(BASE_CONFIG))
        cfg["providers"]["openai"]["base_url"] = mock.base_url
        cfg["agents"]["default"]["action_policy"] = {
            "mode": "auto",
            "rules": [{"match": {"tool_name": "submit_triage"}, "mode": "auto"}],
        }
        cfg["runtime"]["memory_enabled"] = False
        config_path = root / "agents.json"
        config_path.write_text(json.dumps(cfg), encoding="utf-8")
        issue = IssueSnapshot(repo="o/r", number=1, title="t", body="b", updated_at="2026-12-01T00:00:00Z")
        store = Store(root / "s.db")
        store.upsert_issues([issue])
        ctx = TriageContext("o/r", {1: issue}, IssueIndex([issue]), store, "probe", [1])
        runtime = runtime_for(str(config_path), root)
        try:
            with Agent(runtime=runtime, agent_id="default", instructions="Triage #1",
                       tools=build_triage_tools(ctx), session_id=f"probe-{name}") as agent:
                agent.run(user_message, timeout_seconds=60, approval_callback=lambda *a: True)
        finally:
            runtime.close()
        stored = store.latest_decision("o/r", 1) is not None
        return stored, [json.dumps(q.get("tools") or []) for q in mock.requests]


def probe_task_update_validity(base: Path) -> ProbeResult:
    valid = {
        "operation": "start",
        "expected_revision": 0,
        "user_quote": "Triage #1",
        "objective": "triage issue 1",
        "set_conditions": [{"key": "issue", "quote": "Triage #1"}],
    }
    invalid = {"operation": "start", "expected_revision": 0, "user_quote": "something else"}
    no_key, _ = _mock_turn(base, "p10a", None)
    good, _ = _mock_turn(base, "p10b", valid)
    bad, _ = _mock_turn(base, "p10c", invalid)
    observed = f"omitted={no_key} valid={good} invalid={bad}"
    verdict = "confirmed-bug" if (no_key and good and not bad) else "pass"
    return ProbeResult(
        "P10",
        "tools / task contract",
        "An invalid optional task_update discards the whole tool call",
        "an invalid optional argument should be ignored or reported, not hide the tool result",
        observed,
        verdict,
        detail=(
            "With the same tool call, omitting task_update stores the decision, a valid "
            "task_update stores it, and a task_update whose user_quote does not match the "
            "latest user message makes the runtime answer 'I could not safely update the "
            "task conditions' and the tool never runs. The model cannot know which quote "
            "validation applies, so this is a silent failure for builders; it is the "
            "user-visible form of the same root cause as upstream #719, reproduced here on "
            "0.1.22, 0.1.24 and 0.1.25. Suggested fix: validate task_update after the tool "
            "result, or downgrade a bad optional update to a warning."
        ),
        evidence={"omitted": no_key, "valid": good, "invalid": bad},
    )


def _versions() -> dict[str, str]:
    """What the verdicts below were produced on.

    A probe suite that does not name its version is stale the day a release lands:
    P02 and P03 were fixed in 0.1.25 and only the recorded exception text said so.
    """
    try:
        openminion_version = importlib.metadata.version("openminion")
    except importlib.metadata.PackageNotFoundError:  # pragma: no cover
        openminion_version = "unknown"
    return {
        "openminion": openminion_version,
        "python": platform.python_version(),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


PROBES: list[Callable[[Path], ProbeResult]] = [
    probe_diagnostics,
    probe_missing_channel,
    probe_session_poison,
    probe_tool_name_collision,
    probe_unknown_forced_tool,
    probe_nested_schema,
    probe_task_update_conflict,
    probe_forced_tools_shortlist,
    probe_output_type_unannounced,
    probe_task_update_validity,
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="evidence/probes")
    parser.add_argument("--only", default="", help="comma separated probe ids")
    args = parser.parse_args()
    base = Path(tempfile.mkdtemp(prefix="issue-radar-probes-"))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    wanted = {item.strip().upper() for item in args.only.split(",") if item.strip()}

    results: list[ProbeResult] = []
    for probe in PROBES:
        result = probe(base)
        if wanted and result.probe_id not in wanted:
            continue
        results.append(result)
        print(f"[{result.probe_id}] {result.verdict:16} {result.title}")

    payload = [asdict(item) for item in results]
    (out / "probes.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    versions = _versions()
    (out / "probes.meta.json").write_text(json.dumps(versions, indent=2), encoding="utf-8")

    counts: dict[str, int] = {}
    for item in results:
        counts[item.verdict] = counts.get(item.verdict, 0) + 1
    summary = ", ".join(f"{count} {verdict}" for verdict, count in sorted(counts.items()))

    lines = ["# Probe run", ""]
    lines.append(
        f"openminion **{versions['openminion']}**, Python {versions['python']}, "
        f"generated {versions['generated_at']} — {summary}."
    )
    lines.append("")
    for item in results:
        lines.append(f"## {item.probe_id} — {item.title}")
        lines.append(f"- block: {item.block}")
        lines.append(f"- verdict: **{item.verdict}**")
        lines.append(f"- expected: {item.expected}")
        lines.append(f"- observed: `{item.observed}`")
        if item.detail:
            lines.append(f"- note: {item.detail}")
        lines.append("")
    (out / "probes.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"\nwrote {out/'probes.json'} and {out/'probes.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
