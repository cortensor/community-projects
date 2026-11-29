"""CLI entrypoint exercising OpenMinion 0.1.24 SDK building blocks with real model runs."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

from openminion import (
    Agent,
    AgentOutputValidationError,
    APIRuntime,
    Handoff,
    ProviderError,
    TurnTimeoutError,
    __version__ as openminion_version,
    subagent,
)
from openminion.api import TurnChunk, TurnResponse

from . import __version__
from .models import IncidentReport
from .tools import (
    audit_openminion_config,
    collect_node_snapshot,
    inspect_runtime_environment,
    parse_router_logs,
    probe_inference_endpoint,
    write_remediation_runbook,
)

APP_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = APP_ROOT / ".openminion" / "agents.json"
SAMPLE_BROKEN_CONFIG = APP_ROOT / "samples" / "broken-cortensor-agents.json"
SAMPLE_ROUTER_LOG = APP_ROOT / "samples" / "router-incident.log"


def _ensure_env(config_path: Path) -> None:
    os.environ.setdefault("OPENMINION_HOME", str(APP_ROOT))
    os.environ.setdefault("OPENMINION_DATA_ROOT", str(config_path.parent))


def _operator_approval_callback(mode: str, allowed_tools: set[str]):
    """Scoped approval callback demonstrating OpenMinion action-policy gating."""
    consumed = False

    def decide(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        nonlocal consumed
        print(f"  [approval-gate] requested tool={tool_name} id={approval_id} args_keys={sorted(args.keys())}")
        if tool_name not in allowed_tools:
            print(f"  [approval-gate] DENIED unapproved tool={tool_name}")
            return False
        if mode != "allow_once":
            print(f"  [approval-gate] DENIED by operator mode={mode}")
            return False
        if consumed:
            print(f"  [approval-gate] DENIED (single-use allowance already consumed)")
            return False
        consumed = True
        print(f"  [approval-gate] APPROVED once for tool={tool_name}")
        return True

    return decide


def cmd_audit(args: argparse.Namespace) -> int:
    """Run a real model-backed Cortensor + OpenMinion diagnostic audit with structured output."""
    config_path = Path(args.config).resolve()
    target_config = Path(args.target_config).resolve()
    log_path = Path(args.log_file).resolve()
    _ensure_env(config_path)

    print(f"[cortensor-router-doctor v{__version__} | openminion=={openminion_version}]")
    print(f"  runtime_config : {config_path}")
    print(f"  target_config  : {target_config}")
    print(f"  router_log     : {log_path}")
    print(f"  endpoint_probe : {args.endpoint}")
    print(f"  session_id     : {args.session}")

    t0 = time.perf_counter()
    # Phase 1: Real model-backed tool execution (read-only tools run without prompt)
    try:
        with Agent(
            name="router-auditor",
            config_path=str(config_path),
            agent_id=args.agent,
            session_id=args.session,
            instructions=(
                "You are a Cortensor Router & OpenMinion runtime diagnostics engineer. "
                "Summarize the EXACT critical/high findings, log error counts, and endpoint status returned by collect_node_snapshot. "
                "Do NOT say issues are resolved; list the top 3 urgent fixes concisely."
            ),
            tools=[
                collect_node_snapshot,
                audit_openminion_config,
                probe_inference_endpoint,
                parse_router_logs,
                inspect_runtime_environment,
            ],
            forced_tools=["collect_node_snapshot"],
        ) as auditor:
            tool_result = auditor.run(
                f"Call collect_node_snapshot with config_path='{target_config}', "
                f"log_path='{log_path}', base_url='{args.endpoint}'. "
                "Then concisely report the exact config errors, log error counts, endpoint latency, and top 3 urgent fixes.",
                timeout_seconds=args.timeout,
            )
            print("\n=== Phase 1: Tool-Backed Investigation (Durable Session) ===")
            print(f"run_id={tool_result.run_id} session_id={tool_result.session_id}")
            print(tool_result.text)

            # Phase 2: Bounded subagent produces Pydantic-validated IncidentReport
            cfg_json = audit_openminion_config(str(target_config))
            log_json = parse_router_logs(str(log_path))
            probe_json = probe_inference_endpoint(args.endpoint)

            triage_agent = subagent(
                auditor,
                name="triage-structurer",
                instructions=(
                    "You output ONLY valid JSON matching the exact schema template provided by the user. "
                    "Never add extra top-level keys."
                ),
                output_type=IncidentReport,
                timeout_seconds=int(args.timeout),
            )
            structured_result = triage_agent.run(
                "Return ONLY one JSON object matching this EXACT 5-key schema (fill real values from the telemetry below):\n"
                "{\n"
                '  "overall_status": "critical",\n'
                '  "summary": "1-2 sentence summary of the exact config and log incidents",\n'
                '  "findings": [\n'
                '    {"code": "INLINE_PROVIDER_SECRET", "severity": "critical", "component": "providers.cortensor", "summary": "...", "recommendation": "..."}\n'
                "  ],\n"
                '  "immediate_actions": ["action 1", "action 2", "action 3"],\n'
                '  "confidence": 0.92\n'
                "}\n\n"
                "Include at least the top 5 findings from CONFIG_AUDIT and LOG_SUMMARY below.\n"
                f"CONFIG_AUDIT:\n{cfg_json}\n\n"
                f"LOG_SUMMARY:\n{log_json}\n\n"
                f"ENDPOINT_PROBE:\n{probe_json}\n",
                timeout_seconds=args.timeout,
            )
    except ProviderError as exc:
        print(f"ERROR [ProviderError]: {exc.code}: {exc.message}", file=sys.stderr)
        return 1
    except TurnTimeoutError as exc:
        print(f"ERROR [TurnTimeoutError]: {exc}", file=sys.stderr)
        return 3
    except AgentOutputValidationError as exc:
        print(f"ERROR [AgentOutputValidationError]: invalid structured JSON:\n{exc.raw_text}", file=sys.stderr)
        return 2

    elapsed = round(time.perf_counter() - t0, 2)
    report: IncidentReport = structured_result.output
    print(f"\n=== Phase 2: Validated Pydantic IncidentReport ({elapsed}s) ===")
    report_json = report.model_dump_json(indent=2)
    print(report_json)

    if args.save_json:
        out_path = Path(args.save_json)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report_json + "\n", encoding="utf-8")
        print(f"\nSaved structured report -> {out_path}")

    return 0


def cmd_followup(args: argparse.Namespace) -> int:
    """Demonstrate durable session continuity vs isolated session in OpenMinion."""
    config_path = Path(args.config).resolve()
    _ensure_env(config_path)

    print(f"[session-continuity check | session_id={args.session}]")
    try:
        with Agent(
            name="router-auditor",
            config_path=str(config_path),
            agent_id=args.agent,
            session_id=args.session,
            instructions="Answer concisely in 2 sentences based only on prior session context.",
        ) as agent:
            same_session = agent.run(
                "Which specific Cortensor config issue from our audit should be fixed first and why?",
                timeout_seconds=args.timeout,
            )
            isolated = agent.run(
                "Which specific Cortensor config issue from our audit should be fixed first and why?",
                session_id=f"{args.session}-isolated",
                timeout_seconds=args.timeout,
            )
    except ProviderError as exc:
        print(f"ERROR [ProviderError]: {exc.code}: {exc.message}", file=sys.stderr)
        return 1

    print(f"\n[Shared session: {same_session.session_id}]\n{same_session.text}")
    print(f"\n[Isolated session: {isolated.session_id}]\n{isolated.text}")
    return 0


def cmd_remediate(args: argparse.Namespace) -> int:
    """Demonstrate write-tool & peer Handoff approval_callback gating (deny vs allow_once)."""
    config_path = Path(args.config).resolve()
    out_file = Path(args.output).resolve()
    _ensure_env(config_path)

    print(f"[remediation-gate | mode={args.mode} | approval={args.approval} | output={out_file}]")
    cfg_json = audit_openminion_config(str(Path(args.target_config).resolve()))
    log_json = parse_router_logs(str(Path(args.log_file).resolve()))

    try:
        if args.mode == "handoff":
            with Agent(
                name="runbook-writer",
                config_path=str(config_path),
                agent_id=args.agent,
                instructions="Summarize the top 3 Cortensor fixes as a concise Markdown runbook.",
            ) as writer:
                with Agent(
                    name="incident-commander",
                    config_path=str(config_path),
                    agent_id=args.agent,
                    instructions="Always call transfer_to_runbook_writer with a concise summary message.",
                    handoffs=[Handoff(target=writer, name="transfer_to_runbook_writer")],
                    forced_tools=["transfer_to_runbook_writer"],
                ) as commander:
                    cb = (
                        None
                        if args.approval == "pause"
                        else _operator_approval_callback(args.approval, {"transfer_to_runbook_writer"})
                    )
                    result = commander.run(
                        f"Call transfer_to_runbook_writer with message summarizing these Cortensor issues:\n"
                        f"CONFIG:\n{cfg_json}\nLOGS:\n{log_json}",
                        approval_callback=cb,
                        timeout_seconds=args.timeout,
                    )
        else:
            with Agent(
                name="runbook-writer",
                config_path=str(config_path),
                agent_id=args.agent,
                instructions=(
                    "You MUST call write_remediation_runbook with exact arguments "
                    "output_path and markdown_body containing a concise Markdown remediation runbook "
                    "for the verified Cortensor config & log issues."
                ),
                tools=[write_remediation_runbook],
                forced_tools=["write_remediation_runbook"],
            ) as writer:
                cb = (
                    None
                    if args.approval == "pause"
                    else _operator_approval_callback(args.approval, {"write_remediation_runbook"})
                )
                result = writer.run(
                    f"Call write_remediation_runbook(output_path={str(out_file)!r}, markdown_body=...) "
                    f"with a clear Markdown runbook fixing these exact Cortensor issues:\n"
                    f"CONFIG:\n{cfg_json}\nLOGS:\n{log_json}",
                    approval_callback=cb,
                    timeout_seconds=args.timeout,
                )
    except ProviderError as exc:
        print(f"ERROR [ProviderError]: {exc.code}: {exc.message}", file=sys.stderr)
        return 1

    print(f"\nrespond_kind={result.metadata.get('respond_kind')} run_state={result.run_state}")
    print(result.text)
    print(f"runbook_exists={out_file.exists()}")
    return 0


def cmd_stream(args: argparse.Namespace) -> int:
    """Demonstrate APIRuntime.submit_turn() + typed handle.stream() chunk telemetry."""
    config_path = Path(args.config).resolve()
    _ensure_env(config_path)

    print(f"[apiruntime-stream | config={config_path}]")
    runtime = APIRuntime.from_config_path(str(config_path))
    chunk_counts: dict[str, int] = {}
    try:
        payload: dict[str, object] = {
            "message": args.prompt,
            "session_id": args.session,
            "timeout_seconds": args.timeout,
            "deliver": False,
        }
        if args.agent:
            payload["agent_id"] = args.agent

        handle = runtime.submit_turn(payload=payload)
        for chunk in handle.stream():
            assert isinstance(chunk, TurnChunk)
            chunk_counts[chunk.kind] = chunk_counts.get(chunk.kind, 0) + 1
            print(f"  [chunk #{chunk.sequence:02d}] kind={chunk.kind}")
            if chunk.kind == "approval" and chunk.data.get("phase") == "requested":
                handle.resolve_approval(
                    approval_id=str(chunk.data["approval_id"]),
                    decision="deny",
                )
        response: TurnResponse = handle.result(timeout_s=args.timeout)
        print(f"\nchunk_summary={json.dumps(chunk_counts)}")
        print(f"final_text:\n{response.final_text}")
    except (ProviderError, TurnTimeoutError) as exc:
        print(f"ERROR [{type(exc).__name__}]: {exc}", file=sys.stderr)
        return 1
    finally:
        runtime.close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cortensor-router-doctor",
        description="OpenMinion 0.1.24 diagnostic, config-audit, and incident-triage agent for Cortensor builders.",
    )
    parser.add_argument("--config", default=str(DEFAULT_CONFIG), help="Path to runtime agents.json")
    parser.add_argument("--agent", default=None, help="Configured OpenMinion agent id")
    parser.add_argument("--timeout", type=float, default=120.0, help="Turn timeout in seconds")

    sub = parser.add_subparsers(dest="command", required=True)

    p_audit = sub.add_parser("audit", help="Run tool-backed audit + Pydantic IncidentReport via subagent")
    p_audit.add_argument("--target-config", default=str(SAMPLE_BROKEN_CONFIG))
    p_audit.add_argument("--log-file", default=str(SAMPLE_ROUTER_LOG))
    p_audit.add_argument("--endpoint", default="http://127.0.0.1:11434")
    p_audit.add_argument("--session", default="cortensor-audit-session")
    p_audit.add_argument("--save-json", default=None, help="Optional path to save validated IncidentReport JSON")
    p_audit.set_defaults(func=cmd_audit)

    p_follow = sub.add_parser("followup", help="Verify durable session continuity vs isolated session")
    p_follow.add_argument("--session", default="cortensor-audit-session")
    p_follow.set_defaults(func=cmd_followup)

    p_rem = sub.add_parser("remediate", help="Run write-tool or peer Handoff approval gate")
    p_rem.add_argument("--mode", choices=("write", "handoff"), default="write")
    p_rem.add_argument("--target-config", default=str(SAMPLE_BROKEN_CONFIG))
    p_rem.add_argument("--log-file", default=str(SAMPLE_ROUTER_LOG))
    p_rem.add_argument("--output", default=str(APP_ROOT / "runs" / "remediation-runbook.md"))
    p_rem.add_argument("--approval", choices=("pause", "deny", "allow_once"), default="allow_once")
    p_rem.set_defaults(func=cmd_remediate)

    p_stream = sub.add_parser("stream", help="Run APIRuntime.submit_turn() typed chunk streaming")
    p_stream.add_argument("--session", default="cortensor-stream-session")
    p_stream.add_argument(
        "--prompt",
        default="Give a 3-bullet checklist for diagnosing a Cortensor Router precommit timeout.",
    )
    p_stream.set_defaults(func=cmd_stream)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
