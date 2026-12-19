"""Coordinator, rollback-author subagent, and the optional reviewer handoff.

Live turns run only when a provider key is configured. Replay Mode does not
pretend these calls happened.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from dryundo.tools import ALL_TOOLS, READ_TOOLS

COORDINATOR_INSTRUCTIONS = """
You are DryUndo's migration coordinator. You never invent row counts.
Use the tools to inspect the project, read the dry-run, and read the rollback
proof. The checksum is the proof: MATCH means the down-migration restored the
copy, MISMATCH means it did not. Prefer the tool counts over your own guess.
Project rules from earlier in this session still apply. If a rule says not to
drop a column that still has data, and the diff shows that, verdict is destructive.
Return only the MigrationVerdict fields.
""".strip()

ROLLBACK_INSTRUCTIONS = """
You draft a down-migration for one SQLite up-migration.
Use inspect_schema. Return a RollbackPlan. The caller will execute your SQL
on a copy and will ignore your confidence if the checksum does not match.
""".strip()

REVIEWER_INSTRUCTIONS = """
You review a DryUndo migration verdict. Recommend approval only when the
rollback checksum matched and no stored values were lost. Return ReviewDecision.
""".strip()


class MigrationVerdict(BaseModel):
    migration_id: str
    verdict: str = Field(description="safe, destructive, irreversible, or failed")
    rows_losing_data: int
    rows_changed: int
    columns_dropped: list[str]
    irreversible_steps: list[str]
    rollback_checksum_match: bool
    summary: str


class RollbackPlan(BaseModel):
    migration_id: str
    down_sql: str
    notes: str


class ReviewDecision(BaseModel):
    approve_recommendation: bool
    reason: str


def session_id_for(provider: str, project_id: str) -> str:
    safe_provider = "".join(ch for ch in provider.lower() if ch.isalnum() or ch == "-")
    return f"dryundo-{safe_provider}-{project_id}"


def build_reviewer_handoff(runtime: Any, *, model: str | None) -> Any:
    """Build a reviewer Agent and a Handoff whose tool name is transfer_to_reviewer."""

    from openminion import Agent, Handoff

    reviewer = Agent(
        name="reviewer",
        instructions=REVIEWER_INSTRUCTIONS,
        output_type=ReviewDecision,
        runtime=runtime,
        model=model,
    )
    return Handoff(target=reviewer, description="Ask the reviewer whether this migration is safe to apply.")


def run_rollback_author(parent: Any, *, migration_id: str, up_sql: str, schema_hint: str) -> dict[str, Any]:
    from openminion import AgentOutputValidationError, ProviderError, subagent

    author = subagent(
        parent,
        name="rollback-author",
        instructions=ROLLBACK_INSTRUCTIONS,
        tools=[READ_TOOLS[0]],
        output_type=RollbackPlan,
        timeout_seconds=120,
    )
    prompt = (
        f"migration_id={migration_id}\n"
        f"schema:\n{schema_hint}\n"
        f"up_sql:\n{up_sql}\n"
        "Draft down_sql."
    )
    try:
        result = author.run(prompt, timeout_seconds=120)
    except (AgentOutputValidationError, ProviderError) as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    plan = result.output
    if not isinstance(plan, RollbackPlan):
        return {"ok": False, "error": "rollback author returned no RollbackPlan"}
    return {
        "ok": True,
        "plan": plan.model_dump(),
        "run_id": result.run_id,
        "session_id": result.session_id,
        "thread_id": result.thread_id,
    }


def run_coordinator(
    *,
    config_path: str,
    agent_id: str | None,
    model: str | None,
    session_id: str,
    message: str,
    include_apply: bool,
    approval_callback,
    handoff: Any | None = None,
) -> dict[str, Any]:
    from openminion import Agent, AgentOutputValidationError, ProviderError

    tools = ALL_TOOLS if include_apply else READ_TOOLS
    try:
        with Agent(
            name="dryundo",
            instructions=COORDINATOR_INSTRUCTIONS,
            output_type=None if include_apply else MigrationVerdict,
            config_path=config_path,
            agent_id=agent_id,
            model=model,
            tools=tools,
            handoffs=[handoff] if handoff is not None else None,
            session_id=session_id,
        ) as agent:
            result = agent.run(
                message,
                session_id=session_id,
                approval_callback=approval_callback,
                timeout_seconds=180,
            )
    except (AgentOutputValidationError, ProviderError) as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}", "kind": type(exc).__name__}
    output = result.output
    dumped = output.model_dump() if hasattr(output, "model_dump") else output
    metadata = result.metadata or {}
    return {
        "ok": True,
        "output": dumped,
        "text": result.text,
        "run_id": result.run_id,
        "session_id": result.session_id,
        "thread_id": result.thread_id,
        "run_state": result.run_state,
        "respond_kind": metadata.get("respond_kind"),
        "provider": metadata.get("provider"),
        "model": metadata.get("model"),
        "tool_calls_count": metadata.get("tool_calls_count"),
    }
