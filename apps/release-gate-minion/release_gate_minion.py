"""ReleaseGate Minion — Pre-Release Readiness & Safety-Approval Agent built with OpenMinion 0.1.25.

Exercises 9 OpenMinion 0.1.25 building blocks end-to-end against a real model:
  1. APIRuntime + OpenMinionConfig (Ollama & Cortensor provider profiles)
  2. Typed declarative Agent + Pydantic output_type validation (Turn 1)
  3. @openminion.tool read-only tools (auto-allowed by default action_policy)
  4. @openminion.tool write tool gated by approval_callback (Turn 2 — tested APPROVE & DENY)
  5. Handoff delegation to a specialized SecurityReviewer peer agent
  6. Multi-turn session_id continuity across Turns 1 -> 2 -> 3
  7. Streaming progress callbacks via agent.run_stream(on_delta=...)
  8. Runtime diagnostics, stats, and MemoryBundle portability checks
  9. Structured ProviderError / AgentOutputValidationError resilience
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

import openminion
from openminion import (
    APIRuntime,
    Agent,
    AgentOutputValidationError,
    Handoff,
    MemoryBundle,
    ProviderError,
    TurnTimeoutError,
)
from tools_impl import (
    check_release_docs,
    inspect_repo_manifest,
    scan_secrets_and_hygiene,
    write_release_brief,
)

APP_ROOT = Path(__file__).resolve().parent


class ReleaseVerdict(BaseModel):
    repo_name: str = Field(description="Target repository folder name")
    verdict: Literal["APPROVE_RELEASE", "NEEDS_CHANGES", "BLOCK_RELEASE"] = Field(
        description="Final release gate decision"
    )
    score: int = Field(ge=0, le=100, description="Readiness score from 0 to 100")
    blockers: list[str] = Field(default_factory=list, description="Critical issues that block release")
    warnings: list[str] = Field(default_factory=list, description="Non-blocking hygiene or doc warnings")
    recommended_actions: list[str] = Field(default_factory=list, description="Concrete fixes in priority order")
    report_written: bool = Field(default=False, description="Whether write_release_brief succeeded")


def build_agents(
    runtime: APIRuntime,
    *,
    model: str | None = None,
    enable_handoff: bool = True,
    session_id: str | None = None,
) -> tuple[Agent[str, ReleaseVerdict], Agent[str, str], Agent[str, str]]:
    security_reviewer: Agent[str, str] = Agent(
        name="security_reviewer",
        agent_id="security_reviewer",
        runtime=runtime,
        model=model,
        instructions=(
            "You are a focused security triage specialist. Call scan_secrets_and_hygiene "
            "on the repository path and summarize every critical or high finding concisely with file and line numbers."
        ),
        tools=[scan_secrets_and_hygiene],
    )

    handoffs = (
        [
            Handoff(
                target=security_reviewer,
                name="transfer_to_security_reviewer",
                description="Delegate deep secret-leak and unsafe-bind inspection to the security reviewer agent.",
            )
        ]
        if enable_handoff
        else []
    )

    audit_instructions = (
        "You are ReleaseGate Minion, a deterministic pre-release auditor for open-source and Cortensor projects.\n"
        "STRICT EXECUTION RULES:\n"
        "1. Call inspect_repo_manifest(repo_path), scan_secrets_and_hygiene(repo_path), and check_release_docs(repo_path) ONCE EACH using the exact repo_path.\n"
        "2. NEVER call the same tool twice. As soon as you receive the tool results, DO NOT call any more tools.\n"
        "3. Compute verdict strictly from those results:\n"
        "   - BLOCK_RELEASE if critical_count > 0 or has_license is false or version_mismatch is true.\n"
        "   - NEEDS_CHANGES if no critical blockers exist, but missing_docs is non-empty, readme_has_run_command is false, or unpinned_dependencies is non-empty.\n"
        "   - APPROVE_RELEASE only when zero blockers and zero doc/pinning issues exist.\n"
        "4. Output ONLY a single raw JSON object (no markdown fences, no commentary) matching:\n"
        '{"repo_name": str, "verdict": "APPROVE_RELEASE"|"NEEDS_CHANGES"|"BLOCK_RELEASE", '
        '"score": int, "blockers": [str], "warnings": [str], "recommended_actions": [str], "report_written": false}'
    )

    audit_agent: Agent[str, ReleaseVerdict] = Agent(
        name="release_gate",
        agent_id="release_gate",
        runtime=runtime,
        model=model,
        instructions=audit_instructions,
        output_type=ReleaseVerdict,
        tools=[inspect_repo_manifest, scan_secrets_and_hygiene, check_release_docs],
        handoffs=[],
        session_id=session_id,
    )

    triage_agent: Agent[str, str] = Agent(
        name="release_gate_triage",
        agent_id="release_gate",
        runtime=runtime,
        model=model,
        instructions=(
            "You are a security triage coordinator. Call transfer_to_security_reviewer once with the repository path "
            "and return a concise 1-sentence summary of the delegated security result."
        ),
        tools=[],
        handoffs=handoffs,
        session_id=session_id,
    )

    writer_agent: Agent[str, str] = Agent(
        name="release_gate_writer",
        agent_id="release_gate",
        runtime=runtime,
        model=model,
        instructions=(
            "You are the write-gated release publisher for the same session. "
            "Call write_release_brief once with the exact repo_path, verdict, and a concise markdown_summary, "
            "then confirm whether the file was written or blocked."
        ),
        tools=[write_release_brief],
        session_id=session_id,
    )

    return audit_agent, writer_agent, triage_agent


def run_audit(
    repo_path: Path,
    *,
    config_path: Path,
    approve_writes: bool = False,
    request_write: bool = True,
    run_followup_turn: bool = True,
    enable_handoff: bool = True,
    timeout_seconds: float = 120.0,
) -> dict[str, Any]:
    started = time.perf_counter()
    stream_events: list[dict[str, Any]] = []
    approval_events: list[dict[str, Any]] = []

    def on_delta(event: object) -> None:
        stream_events.append({
            "t_ms": round((time.perf_counter() - started) * 1000, 1),
            "type": type(event).__name__,
            "preview": str(event)[:180],
        })

    def approval_callback(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        # Read-only peer handoffs are permitted; only WRITE_SAFE file mutations obey approve_writes.
        if tool_name == "transfer_to_security_reviewer":
            decision = True
        else:
            decision = bool(approve_writes)
        approval_events.append({
            "t_ms": round((time.perf_counter() - started) * 1000, 1),
            "tool_name": tool_name,
            "approval_id": approval_id,
            "arg_keys": sorted(args.keys()),
            "decision": "APPROVED" if decision else "DENIED",
        })
        return decision

    session_id = f"rg-{repo_path.name}-{int(time.time())}"
    runtime = APIRuntime.from_config_path(str(config_path), logging_mode="interactive")
    try:
        audit_agent, writer_agent, triage_agent = build_agents(
            runtime,
            enable_handoff=enable_handoff,
            session_id=session_id,
        )

        # Turn 1: Read-only tools -> Typed Pydantic ReleaseVerdict
        prompt1 = (
            f"Audit the repository at exact path: {repo_path.resolve()}\n"
            "Step 1: Call inspect_repo_manifest, scan_secrets_and_hygiene, and check_release_docs ONCE each.\n"
            "Step 2: After receiving those 3 tool results, reply ONLY with valid JSON (no prose) in this exact format:\n"
            '{"repo_name": "' + repo_path.name + '", "verdict": "BLOCK_RELEASE", "score": 25, '
            '"blockers": ["..."], "warnings": ["..."], "recommended_actions": ["..."], "report_written": false}\n'
            'Allowed verdict values: "APPROVE_RELEASE", "NEEDS_CHANGES", "BLOCK_RELEASE".'
        )
        t1 = time.perf_counter()
        result1 = audit_agent.run_stream(
            prompt1,
            session_id=session_id,
            on_delta=on_delta,
            timeout_seconds=timeout_seconds,
            approval_callback=approval_callback,
        )
        turn1_ms = round((time.perf_counter() - t1) * 1000, 1)
        verdict_obj = result1.output.model_dump()

        # Optional Handoff delegation turn when critical blockers exist
        handoff_reply: str | None = None
        handoff_ms: float | None = None
        if enable_handoff and verdict_obj["verdict"] == "BLOCK_RELEASE":
            th = time.perf_counter()
            try:
                h_res = triage_agent.run(
                    f"Delegate security triage for {repo_path.resolve()} to transfer_to_security_reviewer now.",
                    session_id=session_id,
                    timeout_seconds=45.0,
                    approval_callback=approval_callback,
                )
                handoff_reply = h_res.text
            except (TurnTimeoutError, Exception) as exc:
                handoff_reply = f"Handoff edge case observed: {type(exc).__name__}: {exc}"
            handoff_ms = round((time.perf_counter() - th) * 1000, 1)

        # Turn 2: Gated WRITE_SAFE tool in the SAME session exercising approval_callback
        write_turn_reply: str | None = None
        turn2_ms: float | None = None
        report_file = repo_path.resolve() / "RELEASE_GATE_REPORT.md"
        if report_file.exists():
            report_file.unlink()

        if request_write:
            summary_md = (
                f"- Score: {verdict_obj['score']}/100\n"
                f"- Blockers: {', '.join(verdict_obj['blockers']) or 'None'}\n"
                f"- Warnings: {', '.join(verdict_obj['warnings']) or 'None'}\n"
                f"- Next action: {', '.join(verdict_obj['recommended_actions'][:2]) or 'Ready to tag'}"
            )
            prompt2 = (
                f"Call write_release_brief now with repo_path={str(repo_path.resolve())!r}, "
                f"verdict={verdict_obj['verdict']!r}, and markdown_summary={summary_md!r}."
            )
            t2 = time.perf_counter()
            res2 = writer_agent.run_stream(
                prompt2,
                session_id=session_id,
                on_delta=on_delta,
                timeout_seconds=timeout_seconds,
                approval_callback=approval_callback,
            )
            turn2_ms = round((time.perf_counter() - t2) * 1000, 1)
            write_turn_reply = res2.text
            verdict_obj["report_written"] = report_file.exists()

        # Turn 3: Multi-turn session continuity check (zero tools)
        followup_reply: str | None = None
        turn3_ms: float | None = None
        if run_followup_turn:
            followup_agent: Agent[str, str] = Agent(
                name="release_gate_followup",
                agent_id="release_gate",
                runtime=runtime,
                instructions=(
                    "You are continuing the same ReleaseGate audit session. "
                    "Answer in 2 concise sentences referencing the earlier audit results without calling tools."
                ),
                tools=[],
                session_id=session_id,
            )
            t3 = time.perf_counter()
            followup_res = followup_agent.run(
                "Based on our earlier audit in this session, state the repository verdict and the single most urgent action in two sentences.",
                session_id=session_id,
                thread_id=result1.thread_id,
                timeout_seconds=timeout_seconds,
            )
            turn3_ms = round((time.perf_counter() - t3) * 1000, 1)
            followup_reply = followup_res.text

        return {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "openminion_version": openminion.__version__,
            "config_file": config_path.name,
            "repo_name": repo_path.name,
            "session_id": result1.session_id or session_id,
            "run_id": result1.run_id,
            "run_state": result1.run_state,
            "approve_writes_mode": approve_writes,
            "request_write": request_write,
            "turn1_audit_ms": turn1_ms,
            "handoff_delegation_ms": handoff_ms,
            "turn2_write_gate_ms": turn2_ms,
            "turn3_session_followup_ms": turn3_ms,
            "verdict": verdict_obj,
            "handoff_reply": handoff_reply,
            "write_turn_reply": write_turn_reply,
            "followup_turn_reply": followup_reply,
            "approval_events": approval_events,
            "stream_event_count": len(stream_events),
            "stream_events_sample": stream_events[:14],
            "stats": result1.stats,
            "metadata": {
                k: v for k, v in result1.metadata.items()
                if isinstance(v, (str, int, float, bool, list, dict, type(None)))
            },
            "memory_bundle_check": {
                "class_available": MemoryBundle is not None,
                "module": MemoryBundle.__module__,
            },
        }
    finally:
        runtime.close()


def run_provider_error_repro() -> dict[str, Any]:
    """Verify OpenMinion 0.1.25 surfaces ProviderError cleanly when a provider endpoint is unreachable."""
    bad_cfg = APP_ROOT / "configs" / "_tmp_bad_endpoint.json"
    bad_cfg.write_text(
        json.dumps(
            {
                "default_agent": "probe",
                "agents": {"probe": {"provider": "ollama", "model": "qwen2.5:3b"}},
                "providers": {
                    "ollama": {
                        "base_url": "http://127.0.0.1:19999",
                        "model": "qwen2.5:3b",
                        "timeout_seconds": 3,
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    t0 = time.perf_counter()
    try:
        with Agent(config_path=str(bad_cfg), agent_id="probe", instructions="Reply OK.") as probe:
            probe.run("ping", timeout_seconds=5.0)
        return {"raised": None, "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1)}
    except (ProviderError, TurnTimeoutError, Exception) as exc:
        return {
            "raised": type(exc).__name__,
            "is_public_provider_error": isinstance(exc, ProviderError),
            "message": str(exc)[:220],
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
        }
    finally:
        if bad_cfg.exists():
            bad_cfg.unlink()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ReleaseGate Minion (OpenMinion 0.1.25 Pre-Release Agent)")
    parser.add_argument("--repo", type=str, default=str(APP_ROOT / "samples" / "leaked-token-router"))
    parser.add_argument("--config", type=str, default=str(APP_ROOT / "configs" / "ollama.json"))
    parser.add_argument("--approve-writes", action="store_true", help="Approve gated write_release_brief tool calls")
    parser.add_argument("--no-write", action="store_true", help="Skip Turn 2 write gate")
    parser.add_argument("--no-followup", action="store_true", help="Skip Turn 3 session continuity check")
    parser.add_argument("--save-run", type=str, default="", help="Save structured run JSON to file")
    parser.add_argument("--probe-provider-error", action="store_true", help="Run unreachable-endpoint ProviderError repro")
    args = parser.parse_args(argv)

    if args.probe_provider_error:
        res = run_provider_error_repro()
        print(json.dumps(res, indent=2))
        return 0

    try:
        record = run_audit(
            Path(args.repo),
            config_path=Path(args.config),
            approve_writes=args.approve_writes,
            request_write=not args.no_write,
            run_followup_turn=not args.no_followup,
        )
    except (AgentOutputValidationError, ProviderError, TurnTimeoutError) as exc:
        print(f"[ERROR] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    if args.save_run:
        out_path = Path(args.save_run)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(record, indent=2), encoding="utf-8")

    print(json.dumps(record, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
