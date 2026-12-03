"""Deterministic 8-probe OpenMinion 0.1.25 SDK verification suite with recorded JSON receipts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel

import openminion
from openminion import Agent, AgentOutputValidationError, tool
from openminion.api.handoff import Handoff, subagent
from openminion.modules.policy.models import PolicyConfig
from openminion.modules.policy.runtime.service import PolicyCtl
from openminion.modules.tool.errors import ToolRuntimeError
from openminion.modules.tool.registry import ToolRegistry
from openminion.modules.tool.schema_service import ToolSchemaService


class _ProbeRuntime:
    def __init__(
        self,
        reply_body: str = "probe-ok",
        *,
        tools: ToolRegistry | None = None,
        action_policy: PolicyCtl | None = None,
    ) -> None:
        self.reply_body = reply_body
        self.tools = tools
        self.action_policy = action_policy
        self.last_payload: dict[str, Any] | None = None
        self.last_kwargs: dict[str, Any] = {}
        self.visible_schemas: list[str] = []

    def run_turn(self, *, payload: dict[str, Any], progress_callback: Any = None, **kwargs: Any) -> dict[str, Any]:
        del progress_callback
        self.last_payload = dict(payload)
        self.last_kwargs = dict(kwargs)
        if self.tools is not None:
            self.visible_schemas = sorted(
                s["name"]
                for s in ToolSchemaService().collect_execution_tool_schemas(registry=self.tools)
            )
        return {
            "body": self.reply_body,
            "id": "probe-turn-1",
            "session_id": payload.get("session_id"),
            "run_id": "probe-run-1",
            "run_state": "completed",
            "metadata": {"thread_id": f"{payload.get('session_id')}:t1"},
            "stats": {"tokens_in": 42, "tokens_out": 18},
        }

    def close(self) -> None:
        return None


class _TriageSchema(BaseModel):
    severity: str
    digest: str


def run_all_probes(out_path: str | Path | None = None) -> dict[str, Any]:
    results: list[dict[str, Any]] = []

    # P01: @tool temporary exposure & cleanup lifecycle
    reg1 = ToolRegistry()
    rt1 = _ProbeRuntime(tools=reg1)

    @tool(min_scope="READ_ONLY", idempotent=True)
    def read_block(chain: str) -> str:
        """Read latest block."""
        return f"{chain}:100"

    Agent(runtime=rt1, tools=[read_block]).run("check")
    results.append(
        {
            "probe_id": "P01",
            "block": "@tool exposure & cleanup",
            "verdict": "PASS" if ("read_block" in rt1.visible_schemas and "read_block" not in reg1.list()) else "FAIL",
            "visible_during_run": rt1.visible_schemas,
            "leaked_after_run": list(reg1.list()),
        }
    )

    # P02: Pydantic output_type prose-wrapped JSON extraction + invalid error contract
    good = Agent(
        runtime=_ProbeRuntime(' Telemetry complete: {"severity": "CRITICAL", "digest": "abc123"} done.'),
        output_type=_TriageSchema,
    ).run("parse")
    bad_caught = False
    try:
        Agent(runtime=_ProbeRuntime("non-json reply"), output_type=_TriageSchema).run("parse")
    except AgentOutputValidationError as exc:
        bad_caught = exc.raw_text == "non-json reply" and exc.validation_error is not None
    results.append(
        {
            "probe_id": "P02",
            "block": "output_type JSON extraction & validation",
            "verdict": "PASS" if (good.output.severity == "CRITICAL" and bad_caught) else "FAIL",
            "extracted": good.output.model_dump(),
        }
    )

    # P03: Bounded subagent() isolation (no parent transcript / no parent dangerous tool inheritance)
    rt3 = _ProbeRuntime()
    parent3 = Agent(runtime=rt3, name="coord", instructions="TOP_SECRET_PROMPT", tools=["danger.exec"])
    child3 = subagent(parent3, name="auditor", instructions="Bounded audit only", timeout_seconds=45)
    child3.run("audit")
    ctx3 = rt3.last_kwargs.get("trusted_subagent_context")
    p03_ok = (
        ctx3 is not None
        and "TOP_SECRET_PROMPT" not in str(rt3.last_payload)
        and "allowed_tools" not in (rt3.last_payload or {})
        and ctx3.parent_transcript_inherited is False
        and ctx3.implicit_memory_write is False
    )
    results.append(
        {
            "probe_id": "P03",
            "block": "subagent() bounded isolation",
            "verdict": "PASS" if p03_ok else "FAIL",
            "tool_allowlist": list(ctx3.tool_allowlist) if ctx3 else [],
        }
    )

    # P04: ActionPolicy dangerous=True risk classification & cleanup
    policy4 = PolicyCtl.with_sqlite(":memory:", config=PolicyConfig(mode="enforce"))
    reg4 = ToolRegistry()
    rt4 = _ProbeRuntime(tools=reg4, action_policy=policy4)
    seen_risk: list[str] = []

    @tool(dangerous=True)
    def stage_cutover(endpoint: str) -> str:
        """Stage routing cutover."""
        return endpoint

    class _PolicyProbeRuntime(_ProbeRuntime):
        def run_turn(self, *, payload: dict[str, Any], progress_callback: Any = None, **kwargs: Any) -> dict[str, Any]:
            seen_risk.append(policy4._risk_registry["stage_cutover"].risk_class)
            return super().run_turn(payload=payload, progress_callback=progress_callback, **kwargs)

    try:
        Agent(runtime=_PolicyProbeRuntime(tools=reg4, action_policy=policy4), tools=[stage_cutover]).run("cutover")
        p04_ok = seen_risk == ["destructive"] and "stage_cutover" not in policy4._risk_registry
    finally:
        policy4.close()
    results.append(
        {
            "probe_id": "P04",
            "block": "ActionPolicy @tool(dangerous=True) destructive risk scoping",
            "verdict": "PASS" if p04_ok else "FAIL",
            "observed_risk_during_run": seen_risk,
        }
    )

    # P05: Upstream Bug #973 / Fix PR #974 — Shared @tool across Parent + Handoff child on shared APIRuntime
    reg5 = ToolRegistry()

    @tool(min_scope="READ_ONLY", idempotent=True)
    def shared_lookup(symbol: str) -> str:
        """Shared lookup."""
        return f"{symbol}:ok"

    class _NestedHandoffRuntime(_ProbeRuntime):
        def run_turn(self, *, payload: dict[str, Any], progress_callback: Any = None, **kwargs: Any) -> dict[str, Any]:
            del progress_callback, kwargs
            if payload.get("session_id") == child5.session_id:
                return {"body": "child-used-shared-tool"}
            transfer = reg5.get("transfer_to_child5").handler
            nested = transfer({"message": "delegate"}, None)
            return {"body": f"parent->{nested['content']}"}

    rt5 = _NestedHandoffRuntime(tools=reg5)
    child5 = Agent(runtime=rt5, name="child5", tools=[shared_lookup])
    parent5 = Agent(runtime=rt5, name="parent5", tools=[shared_lookup], handoffs=[Handoff(target=child5)])
    try:
        res5 = parent5.run("go")
        p05_verdict = "FIXED_IN_PATCHED_RUNTIME"
        p05_detail = res5.text
    except ToolRuntimeError as exc:
        # Stock unpatched openminion==0.1.25 raises ToolRuntimeError: Tool already registered: shared_lookup
        p05_verdict = "CONFIRMED_UPSTREAM_BUG_973"
        p05_detail = str(exc)

    results.append(
        {
            "probe_id": "P05",
            "block": "Shared @tool across Parent + Handoff on single APIRuntime (Issue #973 / PR #974)",
            "verdict": p05_verdict,
            "detail": p05_detail,
        }
    )

    # P06: Session ID deterministic isolation vs explicit override
    rt6 = _ProbeRuntime()
    ag6 = Agent(runtime=rt6, session_id="sentinel-fixed-session")
    r6_a = ag6.run("turn-1")
    r6_b = ag6.run("turn-2", session_id="sentinel-override-session")
    results.append(
        {
            "probe_id": "P06",
            "block": "Session continuity & per-turn override",
            "verdict": "PASS"
            if (r6_a.session_id == "sentinel-fixed-session" and r6_b.session_id == "sentinel-override-session")
            else "FAIL",
            "default_session": r6_a.session_id,
            "override_session": r6_b.session_id,
        }
    )

    summary = {
        "sdk_version": openminion.__version__,
        "upstream_issue": "https://github.com/openminion/openminion/issues/973",
        "upstream_fix_pr": "https://github.com/openminion/openminion/pull/974",
        "probe_count": len(results),
        "probes": results,
    }
    if out_path is not None:
        dest = Path(out_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    report = run_all_probes("artifacts/openminion_probes.json")
    print(json.dumps(report, indent=2))
