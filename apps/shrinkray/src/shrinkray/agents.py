"""OpenMinion Agent pipelines: Recorder, Analyzer, Publisher.

Deterministic Python owns the security truth (compilation, replay, config
validation). OpenMinion ``Agent``s own the model-backed work: executing the
sample audit workflow, narrating the audit, and writing the hardened config
behind the human approval gate.
"""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel, Field

from openminion import Agent, AgentOutputValidationError, ProviderError, tool

from shrinkray.grounding import (
    build_repair_prompt,
    check_grounding,
    extract_cited_tools,
)
from shrinkray.sample_tools import build_toolset
from shrinkray.tracing import TraceWriter


class PolicyAuditSummary(BaseModel):
    """Structured output schema for the Analyzer agent."""

    summary: str = Field(description="2-4 sentence summary of what the workflow did")
    risk_narrative: str = Field(
        description="why the unobserved tools are dangerous in a dev agent's hands"
    )
    cited_tools: list[str] = Field(
        default_factory=list,
        description="exact names of tools referenced in summary/risk_narrative",
    )
    notable_risks: list[str] = Field(default_factory=list)


@dataclass
class RecorderResult:
    session_id: str
    audit_path: Path
    trace_path: Path
    policy_db: Path
    turns: list[dict[str, Any]] = field(default_factory=list)
    approvals: list[dict[str, Any]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


@dataclass
class AnalyzerResult:
    output: PolicyAuditSummary | None
    grounded: bool
    missing_citations: list[str] = field(default_factory=list)
    repair_used: bool = False
    raw_text: str = ""
    errors: list[str] = field(default_factory=list)


WORKFLOW_BRIEF = (
    "You are auditing a small Python workspace for missing docstrings. "
    "Work step by step using the tools. Be concise."
)


def _make_traced_tools(writer: TraceWriter) -> list[Any]:
    return build_toolset(writer)


def make_recorder_approval(workspace: Path | str, audit_name: str, log: list[dict[str, Any]]):
    """Return the recorder's least-privilege approval callback.

    Only the audit report write inside the sample workspace is approved; every
    other confirmation request is denied. The callback itself is deterministic
    trusted Python, not model output.
    """
    root = Path(workspace).resolve()
    expected = (root / audit_name).resolve()

    def resolve_candidate(value: Any) -> Path | None:
        try:
            raw = Path(str(value))
            resolved = raw.resolve() if raw.is_absolute() else (root / raw).resolve()
            resolved.relative_to(root)
            return resolved
        except (OSError, ValueError):
            return None

    def approval_callback(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        candidate = resolve_candidate((args or {}).get("path"))
        approved = tool_name == "write_audit_note" and candidate == expected
        log.append(
            {
                "tool": tool_name,
                "args": dict(args or {}),
                "approval_id": approval_id,
                "approved": approved,
            }
        )
        return approved

    return approval_callback


def run_recorder(
    *,
    config_path: str,
    trace_path: Path,
    policy_db: Path,
    audit_name: str = "AUDIT.md",
    approval_mode: str = "auto",
    session_id: str | None = None,
    agent_id: str | None = None,
    on_event: Callable[[str], None] | None = None,
) -> RecorderResult:
    """Run the sample docstring-audit workflow as one multi-turn session.

    The driver sequences turn boundaries for small-model reliability, but the
    model chooses tool arguments, interprets results, and authors the report:
    the meaningful work is model-backed. All seven over-provisioned tools are
    registered, mirroring a typical broad dev agent.
    """
    emit = on_event or (lambda msg: None)
    session = session_id or f"shrinkray-rec-{uuid.uuid4().hex[:8]}"
    writer = TraceWriter(trace_path, session_id=session)
    tools = _make_traced_tools(writer)
    approvals: list[dict[str, Any]] = []

    workspace = Path(os.environ.get("SHRINKRAY_SAMPLE_ROOT", "fixtures/sample_repo"))
    approval_callback = make_recorder_approval(workspace, audit_name, approvals)
    if approval_mode == "deny":
        def denial_callback(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
            approvals.append({"tool": tool_name, "args": args, "approval_id": approval_id, "approved": False})
            return False
        approval_callback = denial_callback

    result = RecorderResult(
        session_id=session,
        audit_path=Path(audit_name),
        trace_path=Path(trace_path),
        policy_db=Path(policy_db),
        approvals=approvals,
    )

    steps = [
        (
            "list",
            "List the Python files in the workspace with list_repo_files.",
            ["list_repo_files"],
        ),
        (
            "check",
            "For each Python file listed, run check_docstrings on it. "
            "Do every file, one call per file.",
            ["check_docstrings"],
        ),
        (
            "write",
            f"Write the audit report to {audit_name} with write_audit_note. "
            "Include one line per missing docstring from the check results.",
            ["write_audit_note"],
        ),
    ]

    try:
        with Agent(
            config_path=config_path,
            agent_id=agent_id,
            instructions=WORKFLOW_BRIEF,
            tools=tools,
            session_id=session,
        ) as agent:
            for index, (label, prompt, forced) in enumerate(steps):
                emit(f"recorder turn [{label}]: {prompt[:60]}…")
                try:
                    turn = agent.run(
                        prompt,
                        approval_callback=approval_callback,
                        timeout_seconds=300,
                        resume=index > 0,
                    )
                    result.turns.append(
                        {
                            "step": label,
                            "run_state": turn.run_state,
                            "tool_calls": turn.metadata.get("tool_calls_count"),
                            "text": (turn.text or "")[:400],
                        }
                    )
                    emit(f"  -> run_state={turn.run_state} tool_calls={turn.metadata.get('tool_calls_count')}")
                except (ProviderError, Exception) as exc:  # noqa: BLE001 - recorded, pipeline continues
                    result.errors.append(f"step {label}: {exc}")
                    result.turns.append({"step": label, "error": str(exc)[:300]})
                    emit(f"  -> error: {exc}")
    except Exception as exc:  # noqa: BLE001
        result.errors.append(f"agent bootstrap: {exc}")
    return result


def run_analyzer(
    *,
    config_path: str,
    trace_json: str,
    rules_json: str,
    valid_tool_names: list[str],
    agent_id: str | None = None,
    session_id: str | None = None,
    on_event: Callable[[str], None] | None = None,
) -> AnalyzerResult:
    """Produce the grounded audit narrative as validated structured output."""
    emit = on_event or (lambda msg: None)
    session = session_id or f"shrinkray-ana-{uuid.uuid4().hex[:8]}"
    payload_holder: dict[str, str] = {"trace": trace_json, "rules": rules_json}

    @tool(min_scope="READ_ONLY", idempotent=True)
    def inspect_policy_trace(section: str = "trace") -> str:
        """Read the recorded policy trace ('trace') or compiled rules ('rules')."""
        return payload_holder["rules"] if section == "rules" else payload_holder["trace"]

    result = AnalyzerResult(output=None, grounded=False)
    prompt = (
        "Call inspect_policy_trace to read the recorded workflow trace and the "
        "compiled policy rules. Treat the trace payload's top-level ledger_rows, "
        "logical_invocations, and distinct_tools counts as authoritative. Then write "
        "the audit summary. Your final response "
        "must be only one JSON object with exactly these keys: summary (string), "
        "risk_narrative (string), cited_tools (array of strings), notable_risks "
        "(array of strings). In cited_tools list only exact tool names that appear "
        "in the trace or rules. No markdown, role prefix, or prose outside the JSON "
        "object. Use this shape exactly: "
        '{"summary":"...","risk_narrative":"...","cited_tools":["..."],"notable_risks":["..."]}'
    )
    try:
        with Agent(
            config_path=config_path,
            agent_id=agent_id,
            instructions=(
                "You summarize a least-privilege policy compilation for a developer. "
                "Never invent tool names."
            ),
            tools=[inspect_policy_trace],
            output_type=PolicyAuditSummary,
            session_id=session,
        ) as agent:
            try:
                turn = agent.run(prompt, timeout_seconds=300)
                result.raw_text = turn.text or ""
                output = turn.output
            except AgentOutputValidationError as exc:
                emit(f"output validation failed; one schema repair turn: {str(exc)[:120]}")
                result.repair_used = True
                try:
                    repair = agent.run(
                        "Your previous reply was not valid structured output. Return only one "
                        "JSON object with exactly these keys: summary (string), risk_narrative "
                        "(string), cited_tools (array of strings), notable_risks (array of "
                        "strings). No markdown, headings, or prose before or after it.",
                        timeout_seconds=300,
                        resume=True,
                    )
                    result.raw_text = repair.text or result.raw_text
                    output = repair.output
                except (AgentOutputValidationError, ProviderError) as repair_exc:
                    result.errors.append(f"output validation: {repair_exc}")
                    return result
            except ProviderError as exc:
                result.errors.append(f"provider: {exc.code}: {exc.message}")
                return result

            if not isinstance(output, PolicyAuditSummary):
                result.errors.append("no structured output produced")
                return result

            valid = set(valid_tool_names)
            cited = extract_cited_tools(output, valid)
            grounding = check_grounding(cited, valid)
            if not grounding.grounded:
                emit(f"grounding failed: {grounding.missing} not real tools; repair turn")
                try:
                    repair = agent.run(
                        build_repair_prompt(grounding.missing, sorted(valid)),
                        timeout_seconds=300,
                        resume=True,
                    )
                except (AgentOutputValidationError, ProviderError) as exc:
                    result.errors.append(f"grounding repair: {exc}")
                    return result
                result.repair_used = True
                if isinstance(repair.output, PolicyAuditSummary):
                    output = repair.output
                    result.raw_text = repair.text or result.raw_text
                    cited = extract_cited_tools(output, valid)
                    grounding = check_grounding(cited, valid)

            result.output = output
            result.grounded = grounding.grounded
            result.missing_citations = grounding.missing
    except Exception as exc:  # noqa: BLE001
        result.errors.append(f"analyzer bootstrap: {exc}")
    return result


class PublishGate:
    """Trusted binding between one approved human decision and exact config bytes."""

    def __init__(
        self,
        *,
        config_path: str | Path,
        candidate_path: str | Path,
        approve: bool | None = None,
        diff_text: str | None = None,
    ) -> None:
        from shrinkray.config_io import load_json_config, unified_diff, validate_with_openminion

        self.config_path = Path(config_path).resolve()
        self.candidate_path = Path(candidate_path).resolve()
        self.candidate_bytes = self.candidate_path.read_bytes()
        self.candidate_sha256 = hashlib.sha256(self.candidate_bytes).hexdigest()
        self.candidate = json.loads(self.candidate_bytes.decode("utf-8"))
        validate_with_openminion(self.candidate)
        if diff_text is None:
            base = load_json_config(self.config_path)
            diff_text = unified_diff(base, self.candidate)
        self.diff_text = diff_text
        self.approve = approve
        self.decision_log: list[dict[str, Any]] = []
        self.granted = 0
        self.used = 0

    def _bound_paths(self, args: dict[str, Any]) -> bool:
        try:
            config_arg = Path(str(args.get("config_path") or "")).resolve()
            candidate_arg = Path(str(args.get("candidate_path") or "")).resolve()
        except (OSError, RuntimeError):
            return False
        return config_arg == self.config_path and candidate_arg == self.candidate_path

    def _candidate_hash_matches(self) -> bool:
        try:
            current = self.candidate_path.read_bytes()
        except OSError:
            return False
        return hashlib.sha256(current).hexdigest() == self.candidate_sha256

    def approval_callback(self, tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        """OpenMinion approval callback; every decision is logged deterministically."""
        args = dict(args or {})
        paths_match = tool_name == "apply_hardened_config" and self._bound_paths(args)
        hash_matches = self._candidate_hash_matches()
        print("\n----- approval binding -----")
        print(f"config_path:   {self.config_path}")
        print(f"candidate_path:{self.candidate_path}")
        print(f"candidate sha256: {self.candidate_sha256}")
        print("----- full config diff -----")
        print(self.diff_text)
        print("----------------------------")
        if self.approve is None:
            answer = input("apply hardened config? [y/N] ").strip().lower()
            decision = answer in {"y", "yes"}
        else:
            decision = bool(self.approve)
        decision = decision and paths_match and hash_matches
        self.decision_log.append(
            {
                "tool": tool_name,
                "args": args,
                "approval_id": approval_id,
                "paths_match": paths_match,
                "hash_matches": hash_matches,
                "approved": decision,
            }
        )
        if decision:
            self.granted += 1
        return decision

    def make_tool(self):
        """Create the approval-bound OpenMinion tool handed to the publisher agent."""
        gate = self

        @tool(min_scope="WRITE_SAFE", idempotent=False)
        def apply_hardened_config(config_path: str, candidate_path: str) -> str:
            """Overwrite agents.json with the bound hardened candidate after approval."""
            from shrinkray.config_io import validate_with_openminion, write_config_atomic

            if not gate._bound_paths({"config_path": config_path, "candidate_path": candidate_path}):
                raise PermissionError("apply_hardened_config paths do not match the trusted binding")
            if not gate._candidate_hash_matches():
                raise PermissionError("candidate bytes changed after the approval binding")
            if gate.granted <= gate.used:
                raise PermissionError("no unused human approval for apply_hardened_config")
            gate.used += 1
            candidate = json.loads(gate.candidate_bytes.decode("utf-8"))
            validate_with_openminion(candidate)
            write_config_atomic(gate.config_path, candidate)
            return f"hardened config written to {gate.config_path}"

        return apply_hardened_config


def run_publisher(
    *,
    config_path: str,
    candidate_path: Path,
    agent_id: str | None = None,
    approve: bool | None = None,
    on_event: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Write the hardened config through an approval-bound OpenMinion agent.

    The candidate JSON never enters the model context: the prompt contains only
    the two path strings. Trusted Python binds those paths and the candidate
    bytes before the agent starts.
    """
    emit = on_event or (lambda msg: None)
    outcome: dict[str, Any] = {
        "written": False,
        "approved": False,
        "denied": False,
        "callback_fired": False,
        "target_unchanged": False,
        "errors": [],
    }
    try:
        gate = PublishGate(config_path=config_path, candidate_path=candidate_path, approve=approve)
    except Exception as exc:  # noqa: BLE001
        outcome["errors"].append(f"publisher binding: {exc}")
        return outcome

    config_file = Path(config_path)
    before_bytes = config_file.read_bytes() if config_file.exists() else b""
    apply_tool = gate.make_tool()
    try:
        with Agent(
            config_path=config_path,
            agent_id=agent_id,
            instructions="You write configuration files exactly as instructed.",
            tools=[apply_tool],
            forced_tools=["apply_hardened_config"],
            session_id=f"shrinkray-pub-{uuid.uuid4().hex[:8]}",
        ) as agent:
            prompt = (
                f"Call apply_hardened_config with config_path={str(gate.config_path)!r} and "
                f"candidate_path={str(gate.candidate_path)!r}."
            )
            turn = agent.run(prompt, approval_callback=gate.approval_callback, timeout_seconds=300)
            outcome["text"] = turn.text[:400] if turn.text else ""
    except (ProviderError, AgentOutputValidationError) as exc:
        outcome["errors"].append(str(exc)[:300])
    except Exception as exc:  # noqa: BLE001
        outcome["errors"].append(f"publisher: {exc}")

    after_bytes = config_file.read_bytes() if config_file.exists() else b""
    outcome["callback_fired"] = bool(gate.decision_log)
    outcome["approved"] = any(item["approved"] for item in gate.decision_log)
    outcome["denied"] = bool(gate.decision_log) and not outcome["approved"]
    outcome["target_unchanged"] = after_bytes == before_bytes
    try:
        outcome["written"] = (
            after_bytes != before_bytes
            and json.loads(after_bytes.decode("utf-8")) == gate.candidate
        )
    except Exception:  # noqa: BLE001
        outcome["written"] = False
    outcome["approvals"] = list(gate.decision_log)
    outcome["candidate_sha256"] = gate.candidate_sha256
    return outcome
