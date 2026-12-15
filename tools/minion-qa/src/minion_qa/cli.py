"""CLI entrypoint for MinionQA."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .checks import probe_provider_config
from .ledger import QALedger
from .runner import run_agent_audit, run_api_runtime_audit


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="minion-qa",
        description="OpenMinion 0.1 SDK QA, preflight, and regression verification agent.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    audit_p = sub.add_parser("audit", help="Run a model-backed QA audit on a local path or GitHub repo")
    audit_p.add_argument("target", nargs="?", default=".", help="Local directory or GitHub owner/repo")
    audit_p.add_argument("--runtime", choices=["agent", "api"], default="agent")
    audit_p.add_argument("--agent", default=None, help="Configured OpenMinion agent_id")
    audit_p.add_argument("--config", default=None, help="Path to agents.json")
    audit_p.add_argument("--session", default=None, help="OpenMinion session_id for continuity")
    audit_p.add_argument("--run-tests", action="store_true", help="Include test execution tool")
    audit_p.add_argument("--approve-exec", action="store_true", help="Approve qa_execute_tests via policy callback")
    audit_p.add_argument("--timeout", type=float, default=120.0)
    audit_p.add_argument("--stream", action="store_true", help="Print streaming progress deltas")
    audit_p.add_argument("--json", action="store_true", help="Output raw JSON outcome")
    audit_p.add_argument("--out", default=None, help="Optional file path to save Markdown/JSON brief")

    probe_p = sub.add_parser("probe", help="Inspect agents.json and probe provider reachability")
    probe_p.add_argument("--config", default=None, help="Path to agents.json")

    hist_p = sub.add_parser("history", help="Show recorded QA runs from the application ledger")
    hist_p.add_argument("target", nargs="?", default=None)
    hist_p.add_argument("--limit", type=int, default=10)

    args = parser.parse_args()

    if args.command == "probe":
        res = probe_provider_config(args.config)
        print(res.model_dump_json(indent=2))
        return 0 if res.reachable else 1

    if args.command == "history":
        rows = QALedger().list_recent(target=args.target, limit=args.limit)
        if not rows:
            print("No QA runs recorded yet.")
            return 0
        for row in rows:
            print(
                f"{row.created_at} | {row.request_id} | {row.verdict} ({row.score}/100) | "
                f"target={row.target} | session={row.openminion_session_id}"
            )
        return 0

    if args.command == "audit":
        delta_cb = (lambda ev: print(f"[stream] {ev}", flush=True)) if args.stream else None
        if args.runtime == "api":
            outcome = run_api_runtime_audit(
                args.target,
                agent_id=args.agent,
                config_path=args.config,
                session_id=args.session,
                run_tests=args.run_tests,
                approve_exec=args.approve_exec,
                timeout_seconds=args.timeout,
            )
        else:
            outcome = run_agent_audit(
                args.target,
                agent_id=args.agent,
                config_path=args.config,
                session_id=args.session,
                run_tests=args.run_tests,
                approve_exec=args.approve_exec,
                timeout_seconds=args.timeout,
                on_delta=delta_cb,
            )

        if args.json:
            payload = {
                "request_id": outcome.request_id,
                "runtime_mode": outcome.runtime_mode,
                "session_id": outcome.session_id,
                "trace_id": outcome.trace_id,
                "run_id": outcome.run_id,
                "approvals_seen": outcome.approvals_seen,
                "stream_events": outcome.stream_events,
                "sdk_notes": outcome.sdk_notes,
                "error": outcome.error,
                "report": outcome.report.model_dump() if outcome.report else None,
            }
            text_out = json.dumps(payload, indent=2)
        else:
            if outcome.report is None:
                text_out = (
                    f"[MinionQA FAILED] request_id={outcome.request_id}\n"
                    f"error: {outcome.error}\n"
                    f"raw_text: {outcome.raw_text[:500]}"
                )
            else:
                r = outcome.report
                lines = [
                    f"=== MinionQA Readiness Brief ({r.verdict} — {r.score}/100) ===",
                    f"Target:      {r.target}",
                    f"Request ID:  {outcome.request_id}",
                    f"Runtime:     {outcome.runtime_mode} (session={outcome.session_id}, run={outcome.run_id})",
                    f"Regression:  {r.regression_delta}",
                    f"Summary:     {r.summary}",
                    "",
                    "Blockers:",
                    *([f"  - {b}" for b in r.blockers] or ["  - None"]),
                    "Warnings:",
                    *([f"  - {w}" for w in r.warnings] or ["  - None"]),
                    "Passed checks:",
                    *([f"  - {p}" for p in r.passed_checks] or ["  - None"]),
                    "Next actions:",
                    *([f"  - {a}" for a in r.next_actions] or ["  - None"]),
                ]
                if outcome.approvals_seen:
                    lines.append(f"Approvals:   {json.dumps(outcome.approvals_seen)}")
                if outcome.sdk_notes:
                    lines.append(f"SDK Notes:   {'; '.join(outcome.sdk_notes)}")
                text_out = "\n".join(lines)

        print(text_out)
        if args.out:
            Path(args.out).write_text(text_out + "\n", encoding="utf-8")
        return 0 if outcome.report is not None else 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
