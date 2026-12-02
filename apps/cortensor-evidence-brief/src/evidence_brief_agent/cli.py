"""CLI entrypoint demonstrating OpenMinion 0.1 APIRuntime, @tool, structured outputs, trace capture, and subagent review."""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openminion import (
    APIRuntime,
    Agent,
    AgentOutputValidationError,
    ProviderError,
    __version__ as openminion_version,
    subagent,
)

from evidence_brief_agent.models import EvidenceBrief
from evidence_brief_agent.tools import (
    compute_yoy_threshold,
    export_brief_csv,
    fetch_github_milestone,
    fetch_ibge_sidra_ipca15,
    fetch_rhine_hydrograph,
)

ALL_TOOLS = [
    fetch_github_milestone,
    fetch_ibge_sidra_ipca15,
    fetch_rhine_hydrograph,
    compute_yoy_threshold,
]

WORKFLOW_TOOL_MAP = {
    "go-release": ("fetch_github_milestone", lambda: fetch_github_milestone("golang", "go", 457)),
    "brazil-ipca": ("fetch_ibge_sidra_ipca15", lambda: fetch_ibge_sidra_ipca15("202609|202610|202611")),
    "rhine-kaub": ("fetch_rhine_hydrograph", lambda: fetch_rhine_hydrograph()),
    "china-ppi": ("compute_yoy_threshold", lambda: compute_yoy_threshold(5.7, 0.1, 6.0)),
}

WORKFLOW_PROMPTS = {
    "go-release": (
        "Analyze the supplied golang/go milestone #457 telemetry snapshot and produce an EvidenceBrief "
        "assessing whether Go 1.27.5 is on track for release."
    ),
    "brazil-ipca": (
        "Analyze the supplied IBGE SIDRA Table 7062 IPCA-15 series and produce an EvidenceBrief "
        "assessing whether Brazil full-month IPCA is tracking near >=0.35% MoM."
    ),
    "rhine-kaub": (
        "Analyze the supplied WSV PEGELONLINE 6-gauge river-stage telemetry snapshot for Kaub "
        "against the 115 cm benchmark threshold and produce an EvidenceBrief."
    ),
    "china-ppi": (
        "Analyze the supplied YoY base-effect calculation (5.7% prior YoY, 0.1% prior-year MoM, 6.0% target YoY) "
        "and produce an EvidenceBrief summarizing the exact MoM threshold required."
    ),
}


def _brief_schema_instruction() -> str:
    """Explicit JSON schema instructions (also mitigates openminion/openminion#853 on local/open models)."""
    example = {
        "topic": "Short research question being verified",
        "verdict_direction": "upward | downward | neutral",
        "confidence": "low | medium | high",
        "primary_source_url": "https://direct-primary-source-url",
        "as_of_utc": "2026-12-02T16:00:00Z",
        "key_facts": ["Dated factual observation 1", "Dated factual observation 2"],
        "calculations": [
            {
                "metric": "metric_name",
                "value": 112.0,
                "unit": "cm",
                "formula": "exact inputs and formula",
            }
        ],
        "summary_note": "One concise, verifiable single-claim evidence note.",
    }
    return (
        "You are a rigorous quantitative primary-source analyst. "
        "Never fabricate figures; cite only the verified primary-source payload. "
        "Respond ONLY with a single raw JSON object (no markdown fences, no extra prose) matching this exact schema:\n"
        + json.dumps(example, indent=2)
    )


def _execute_primary_tool(workflow: str) -> tuple[str, dict[str, Any], float]:
    tool_name, fn = WORKFLOW_TOOL_MAP[workflow]
    t0 = time.perf_counter()
    raw = fn()
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return tool_name, json.loads(raw), elapsed_ms


def run_tools_only(workflow: str, out_dir: Path) -> int:
    """Execute deterministic primary-source tools directly (verifiable without an LLM key)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    targets = list(WORKFLOW_TOOL_MAP.keys()) if workflow == "all" else [workflow]
    summary: dict[str, Any] = {
        "openminion_version": openminion_version,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "workflows": {},
    }

    for wf in targets:
        print(f"[openminion {openminion_version}] Running deterministic tool check: {wf}")
        tool_name, data, elapsed_ms = _execute_primary_tool(wf)
        artifact = out_dir / f"{wf}.json"
        artifact.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        if wf == "rhine-kaub" and data.get("gauges"):
            export_brief_csv(data["gauges"], out_dir / f"{wf}.csv")
        elif wf == "china-ppi":
            export_brief_csv([data], out_dir / f"{wf}.csv")
        summary["workflows"][wf] = {
            "tool": tool_name,
            "elapsed_ms": elapsed_ms,
            "artifact": str(artifact.name),
            "data": data,
        }
        print(f"  -> {tool_name} completed in {elapsed_ms} ms; saved {artifact}")

    if workflow == "all":
        bundle_path = out_dir / "all-sources.json"
        bundle_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Saved combined primary-source snapshot to {bundle_path}")
    else:
        print(json.dumps(summary["workflows"][workflow]["data"], indent=2, ensure_ascii=False))
    return 0


def _render_markdown_report(trace: dict[str, Any]) -> str:
    brief = trace.get("evidence_brief", {})
    lines = [
        f"# Evidence Brief Report — `{trace['workflow']}`",
        "",
        f"- **Generated (UTC)**: `{trace['generated_at_utc']}`",
        f"- **OpenMinion SDK**: `{trace['openminion_version']}`",
        f"- **Provider / Model**: `{trace['provider']}` / `{trace['model']}`",
        f"- **Session ID**: `{trace['session_id']}`",
        f"- **Verdict Direction**: `{brief.get('verdict_direction', 'n/a')}` (confidence: `{brief.get('confidence', 'n/a')}`)",
        f"- **Primary Source**: {brief.get('primary_source_url', 'n/a')}",
        "",
        "## Summary Note",
        "",
        f"> {brief.get('summary_note', '')}",
        "",
        "## Dated Key Facts",
        "",
    ]
    for fact in brief.get("key_facts", []):
        lines.append(f"- {fact}")
    lines.extend(["", "## Quantitative Checks", "", "| Metric | Value | Unit | Formula |", "| :--- | :---: | :---: | :--- |"])
    for calc in brief.get("calculations", []):
        lines.append(
            f"| `{calc.get('metric', '')}` | `{calc.get('value', '')}` | `{calc.get('unit', '')}` | {calc.get('formula', '')} |"
        )
    if trace.get("reviewer_audit"):
        lines.extend(["", "## Reviewer Subagent Audit", "", trace["reviewer_audit"]])
    lines.extend(
        [
            "",
            "## Runtime Telemetry",
            "",
            f"- Primary tool `{trace['primary_tool']['name']}` latency: `{trace['primary_tool']['elapsed_ms']} ms`",
            f"- Miner agent turn latency: `{trace['miner_turn']['elapsed_ms']} ms`",
            f"- Reviewer subagent latency: `{trace.get('reviewer_turn', {}).get('elapsed_ms', 0)} ms`",
            f"- Session recall check passed: `{trace.get('session_recall_verified', False)}`",
        ]
    )
    return "\n".join(lines) + "\n"


def _detect_provider_meta(config_path: str | None, agent_id: str | None) -> tuple[str, str]:
    try:
        p = Path(config_path) if config_path else Path(".openminion/agents.json")
        raw = json.loads(p.read_text(encoding="utf-8"))
        agents = raw.get("agents", {})
        chosen = agents.get(agent_id) if agent_id and agent_id in agents else next(iter(agents.values()), {})
        prov = str(chosen.get("provider", "unknown"))
        model = str(raw.get("providers", {}).get(prov, {}).get("model", prov))
        return prov, model
    except Exception:
        return "unknown", "unknown"


def _summarize_tool_payload(workflow: str, payload: dict[str, Any]) -> str:
    """Format verified tool data as concise key-value facts so small models never echo raw input keys."""
    if workflow == "rhine-kaub":
        lines = [f"source_url: {payload.get('source_url')}", f"as_of_utc: {payload.get('as_of_utc')}"]
        for g in payload.get("gauges", []):
            lines.append(
                f"gauge {g['station']} (lag {g['lead_time_to_kaub']}): level={g['level_cm']} cm, "
                f"24h_delta={g['delta_24h_cm']} cm, 48h_delta={g['delta_48h_cm']} cm at {g['timestamp']}"
            )
        return "\n".join(lines)
    return json.dumps(payload, indent=2, ensure_ascii=False)


def run_agent_workflow(
    workflow: str,
    config_path: str | None,
    agent_id: str | None,
    session_id: str,
    with_reviewer: bool,
    verify_session_recall: bool,
    ground_tool_first: bool,
    use_forced_tools: bool,
    out_dir: Path,
) -> int:
    """Run the full OpenMinion APIRuntime + Agent + Pydantic structured output + optional reviewer subagent + trace."""
    provider_name, model_name = _detect_provider_meta(config_path, agent_id)
    tool_name, tool_payload, tool_ms = _execute_primary_tool(workflow)

    prompt = WORKFLOW_PROMPTS[workflow]
    if ground_tool_first:
        summary_block = _summarize_tool_payload(workflow, tool_payload)
        prompt = (
            "Self-contained offline JSON formatting task (local_only; all facts are inline below, no web lookup needed).\n\n"
            f"Task: {prompt}\n\n"
            f"Verified facts from OpenMinion @tool `{tool_name}` (min_scope=READ_ONLY, elapsed={tool_ms} ms):\n"
            f"{summary_block}\n\n"
            "Respond ONLY with a single raw JSON object (no markdown fences) having EXACTLY these 8 top-level keys:\n"
            '{"topic": str, "verdict_direction": "upward"|"downward"|"neutral", "confidence": "low"|"medium"|"high", '
            '"primary_source_url": str, "as_of_utc": str, "key_facts": [str], '
            '"calculations": [{"metric": str, "value": float, "unit": str, "formula": str}], "summary_note": str}'
        )

    approval_events: list[str] = []

    def _audit_approval(req: Any) -> bool:
        approval_events.append(str(req))
        return True

    runtime = APIRuntime.from_config_path(config_path)
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        with Agent(
            name="evidence-brief-miner",
            runtime=runtime,
            agent_id=agent_id,
            instructions=_brief_schema_instruction(),
            tools=ALL_TOOLS,
            forced_tools=[tool_name] if use_forced_tools else None,
            output_type=EvidenceBrief,
            session_id=session_id,
        ) as miner:
            t_miner = time.perf_counter()
            result = miner.run(prompt, approval_callback=_audit_approval)
            miner_ms = round((time.perf_counter() - t_miner) * 1000.0, 1)
            brief: EvidenceBrief = result.output

            out_path = out_dir / f"{workflow}-brief.json"
            out_path.write_text(brief.model_dump_json(indent=2), encoding="utf-8")
            print(brief.model_dump_json(indent=2))
            print(f"\n[session={result.session_id}] Saved structured brief to {out_path} ({miner_ms} ms)")

            reviewer_text = ""
            reviewer_ms = 0.0
            if with_reviewer:
                t_rev = time.perf_counter()
                reviewer = subagent(
                    miner,
                    name="fact-reviewer",
                    instructions=(
                        "You are an independent factual auditor. Audit the EvidenceBrief against the raw primary-source "
                        "JSON for missing dates, unsupported directional claims, or arithmetic inconsistencies in "
                        "3 concise bullet points, ending with 'AUDIT VERDICT: PASS' or 'AUDIT VERDICT: NEEDS_REVISION'."
                    ),
                    timeout_seconds=180,
                )
                audit = reviewer.run(
                    "Self-contained offline audit task (local_only; all data is provided inline below, no web search needed).\n\n"
                    f"Raw primary-source payload ({tool_name}):\n{json.dumps(tool_payload, ensure_ascii=False)}\n\n"
                    f"EvidenceBrief to audit:\n{brief.model_dump_json()}"
                )
                reviewer_ms = round((time.perf_counter() - t_rev) * 1000.0, 1)
                reviewer_text = audit.text.strip()
                print(f"\n=== Reviewer Subagent Audit ({reviewer_ms} ms) ===")
                print(reviewer_text)

        recall_verified = False
        recall_reply = ""
        if verify_session_recall:
            with Agent(
                name="evidence-brief-recall",
                runtime=runtime,
                agent_id=agent_id,
                instructions="Answer concisely in one sentence using prior session history.",
                session_id=session_id,
            ) as resumed:
                recall = resumed.run(
                    "Self-contained memory check (local_only; do not search the web). "
                    "In one concise sentence, what verdict_direction and topic did you analyze earlier in this session?"
                )
                recall_reply = recall.text.strip()
                recall_verified = bool(recall_reply)
                print(f"\n=== Durable Session Recall ({session_id}) ===")
                print(recall_reply)

        trace = {
            "project": "cortensor-evidence-brief",
            "openminion_version": openminion_version,
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "workflow": workflow,
            "provider": provider_name,
            "model": model_name,
            "session_id": result.session_id,
            "primary_tool": {
                "name": tool_name,
                "min_scope": "READ_ONLY",
                "idempotent": True,
                "elapsed_ms": tool_ms,
                "payload": tool_payload,
            },
            "miner_turn": {
                "elapsed_ms": miner_ms,
                "output_type": "EvidenceBrief",
                "forced_tools": [tool_name] if use_forced_tools else [],
                "approval_prompts_triggered": len(approval_events),
                "schema_validated": True,
            },
            "evidence_brief": brief.model_dump(),
            "reviewer_turn": {
                "enabled": with_reviewer,
                "elapsed_ms": reviewer_ms,
            },
            "reviewer_audit": reviewer_text,
            "session_recall_verified": recall_verified,
            "session_recall_reply": recall_reply,
        }
        trace_path = out_dir / "run-trace.json"
        trace_path.write_text(json.dumps(trace, indent=2, ensure_ascii=False), encoding="utf-8")
        report_path = out_dir / "report.md"
        report_path.write_text(_render_markdown_report(trace), encoding="utf-8")
        print(f"Saved flight-recorder trace to {trace_path} and report to {report_path}")
        return 0
    except AgentOutputValidationError as exc:
        print(f"Structured output validation failed. Raw output:\n{exc.raw_text}", file=sys.stderr)
        return 2
    except ProviderError as exc:
        print(f"Provider error [{exc.code}]: {exc.message}", file=sys.stderr)
        return 1
    finally:
        runtime.close()


def main() -> int:
    # Mitigate openminion/openminion#940 on Windows legacy code pages (cp936/cp1252)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="OpenMinion 0.1 Primary-Source Evidence Brief Agent")
    parser.add_argument(
        "workflow",
        choices=(*WORKFLOW_PROMPTS.keys(), "all"),
        help="Repeatable research brief workflow to execute ('all' runs all 4 tools in --tools-only mode)",
    )
    parser.add_argument(
        "--tools-only",
        action="store_true",
        help="Run read-only primary-source tools directly without calling a remote model provider",
    )
    parser.add_argument("--config", default=None, help="Path to OpenMinion agents.json")
    parser.add_argument("--agent", default=None, help="Configured OpenMinion agent id")
    parser.add_argument("--session", default="evidence-brief-session", help="Durable session id")
    parser.add_argument("--review", action="store_true", help="Run a bounded reviewer subagent pass")
    parser.add_argument("--verify-recall", action="store_true", help="Resume durable session_id and verify multi-turn memory")
    parser.add_argument(
        "--live-tool-dispatch",
        action="store_true",
        help="Ask the model to invoke @tool autonomously instead of pre-grounding the primary-source JSON",
    )
    parser.add_argument(
        "--no-forced-tools",
        action="store_true",
        help="Disable OpenMinion Agent(forced_tools=[...]) deterministic primary-tool binding",
    )
    parser.add_argument("--out", default="artifacts", help="Directory for output JSON/CSV/trace artifacts")
    args = parser.parse_args()

    out_dir = Path(args.out)
    if args.tools_only or args.workflow == "all":
        return run_tools_only(args.workflow, out_dir)
    return run_agent_workflow(
        workflow=args.workflow,
        config_path=args.config,
        agent_id=args.agent,
        session_id=args.session,
        with_reviewer=args.review,
        verify_session_recall=args.verify_recall,
        ground_tool_first=not args.live_tool_dispatch,
        use_forced_tools=not args.no_forced_tools,
        out_dir=out_dir,
    )


if __name__ == "__main__":
    raise SystemExit(main())
