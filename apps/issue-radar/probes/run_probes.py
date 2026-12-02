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
import json
import os
import shutil
import tempfile
import traceback
from dataclasses import dataclass, field, asdict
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


def probe_missing_channel(base: Path) -> ProbeResult:
    root = new_root("p02", base)

    def mutate(cfg: dict[str, Any]) -> None:
        cfg["agents"]["default"].pop("default_channel", None)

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
            agent.run("hi", timeout_seconds=10)
        observed = "Agent.run succeeded without default_channel"
    except Exception as exc:  # noqa: BLE001
        observed = f"{type(exc).__name__}: {exc}"
        verdict = "confirmed-bug"
        detail = (
            "Without default_channel every SDK turn is rejected before the model is "
            "called, even though channel_authenticity.mode defaults to 'warn'. A warn "
            "mode should let the turn proceed with a warning; here it raises. "
            "Tracked upstream as openminion/openminion#874."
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
    root = new_root("p03", base)
    config_missing = write_config(root, mutate=lambda cfg: cfg["agents"]["default"].pop("default_channel", None))
    runtime = runtime_for(config_missing, root)
    first = ""
    try:
        with Agent(
            runtime=runtime,
            agent_id="default",
            instructions="reply ok",
            session_id="poisoned-session",
        ) as agent:
            agent.run("hi", timeout_seconds=10)
    except Exception as exc:  # noqa: BLE001
        first = f"{type(exc).__name__}: {exc}"
    finally:
        runtime.close()

    config_fixed = write_config(root)  # now with default_channel=console
    runtime = runtime_for(config_fixed, root)
    second = ""
    try:
        with Agent(
            runtime=runtime,
            agent_id="default",
            instructions="reply ok",
            session_id="poisoned-session",
        ) as agent:
            agent.run("hi", timeout_seconds=10)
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
    """The runtime asks the model to add task_update to tool calls, but @tool forbids extras."""
    from issue_radar.models import TriageDecision
    from issue_radar.signals import IssueIndex
    from issue_radar.store import Store
    from issue_radar.tools import TriageContext, build_triage_tools

    root = new_root("p07", base)
    store = Store(root / "s.db")
    ctx = TriageContext("o/r", {}, IssueIndex([]), store, "probe", [])
    tools = build_triage_tools(ctx)
    submit = next(item for item in tools if item.tool_decl.name == "submit_triage")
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
    # 1) the runtime's own @tool decorator (extra="forbid")
    @tool(name="plain_probe_tool", idempotent=True)
    def plain_probe_tool(value: str) -> str:
        """probe"""
        return value

    try:
        plain_probe_tool.tool_args_model.model_validate(
            {"value": "x", "task_update": {"operation": "start"}}
        )
        plain_observed = "@tool accepted task_update"
        plain_verdict = "pass"
    except Exception as exc:  # noqa: BLE001
        plain_observed = f"@tool: {type(exc).__name__}: {str(exc).splitlines()[0]}"
        plain_verdict = "confirmed-bug"
    # 2) the project's permissive tool (same call shape)
    submit_observed = "pending"
    try:
        cleaned = {k: v for k, v in payload.items() if k != "task_update"}
        submit.tool_args_model.model_validate(cleaned)
        submit_observed = "permissive_tool validates after stripping task_update"
    except Exception as exc:  # noqa: BLE001
        submit_observed = f"permissive_tool: {type(exc).__name__}"
    return ProbeResult(
        "P07",
        "tools / task contract",
        "The runtime's task_update contract collides with @tool extra='forbid'",
        "a tool call carrying task_update is accepted (or the key is stripped before validation)",
        f"{plain_observed} | {submit_observed}",
        plain_verdict,
        detail=(
            "The injected tool-calling contract tells the model to include `task_update` in "
            "the tool arguments. @tool builds its args model with extra='forbid', so that "
            "same call fails validation, the tool never runs, and the turn can loop. "
            "Observed live: the model produced a correct submit_triage call plus task_update "
            "and the store stayed empty (evidence/requests/req-003.resp.json). Declaring "
            "task_update is refused by the runtime as a reserved argument. Fix: strip "
            "runtime control keys before args validation, as "
            "brain/tools/executor/arguments.py already does for command-style calls. "
            "This project works around it with sdk_tools.permissive_tool."
        ),
        evidence={"payload": payload, "plain": plain_observed, "permissive": submit_observed},
    )


def probe_forced_tools_shortlist(base: Path) -> ProbeResult:
    from mock_provider import MockProvider

    with MockProvider() as mock:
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
                agent.run("go", timeout_seconds=30)
        finally:
            runtime.close()
        names_by_call = [mock.tool_names(i) for i in range(len(mock.requests))]

    names = [n for group in names_by_call for n in group]
    only_forced = bool(names_by_call) and all(set(group) <= {"alpha_tool", "submit_output"} for group in names_by_call) and any(group == ["alpha_tool"] for group in names_by_call)
    return ProbeResult(
        "P08",
        "tools",
        "forced_tools silently removes every other tool from the request",
        "forced_tools guarantees the first call; the rest stay available",
        f"tools per call: {names_by_call}",
        "confirmed-bug" if only_forced else "pass",
        detail=(
            "`forced_tools` is documented as making the first demo exercise a tool. In "
            "practice it also shortlists the request: with seven registered tools and one "
            "forced, the provider receives a single tool. A model that needs a lookup tool "
            "after the forced call cannot use it, which looks like the model ignoring "
            "instructions. Workaround: do not force a tool in production; put the "
            "instruction in the prompt instead."
        ),
        evidence={"tools_per_call": names_by_call},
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
            "validation applies, so this is a silent failure for builders. Suggested fix: "
            "validate task_update after the tool result, or downgrade a bad optional "
            "update to a warning."
        ),
        evidence={"omitted": no_key, "valid": good, "invalid": bad},
    )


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

    lines = ["# Probe run", ""]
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
