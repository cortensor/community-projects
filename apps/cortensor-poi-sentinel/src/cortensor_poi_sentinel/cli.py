"""CLI entrypoint for cortensor-poi-sentinel."""

from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path
import tempfile

from openminion import AgentOutputValidationError, ProviderError, TurnTimeoutError

from cortensor_poi_sentinel.agent_runner import run_poi_audit, run_streamed_audit
from cortensor_poi_sentinel.mock_router import MockCortensorRouter
from cortensor_poi_sentinel.runtime_factory import build_isolated_runtime
from cortensor_poi_sentinel.scanner import (
    compute_consensus,
    probe_endpoint,
    scan_workspace_hygiene,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cortensor-poi-sentinel",
        description="Proof-of-Inference consensus & OpenMinion readiness sentinel.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    scan_cmd = sub.add_parser("scan", help="Scan workspace configs and env files for risks.")
    scan_cmd.add_argument("workspace", nargs="?", default=".")
    scan_cmd.add_argument("--json", action="store_true", dest="as_json")

    probe_cmd = sub.add_parser("probe", help="Probe one or more inference endpoints for PoI consensus.")
    probe_cmd.add_argument("--endpoint", action="append", required=True, help="Endpoint URL (repeatable)")
    probe_cmd.add_argument("--prompt", default='Return JSON {"status":"ok"}')
    probe_cmd.add_argument("--model", default="gpt-oss-20b")
    probe_cmd.add_argument("--expect-key", action="append", default=[])
    probe_cmd.add_argument("--api-key", default=os.getenv("CORTENSOR_API_KEY", ""))

    audit_cmd = sub.add_parser("audit", help="Run full OpenMinion SDK Agent + Critic Subagent audit.")
    audit_cmd.add_argument("workspace", nargs="?", default=".")
    audit_cmd.add_argument("--provider", default="cortensor")
    audit_cmd.add_argument("--model", default=None)
    audit_cmd.add_argument("--base-url", default=None)
    audit_cmd.add_argument("--api-mode", default="openai_chat")
    audit_cmd.add_argument("--endpoint", action="append", default=None, help="Endpoint URL to probe for PoI consensus (repeatable)")
    audit_cmd.add_argument("--timeout", type=int, default=None, help="Per-turn timeout in seconds (default: 30 mock, 180 live)")
    audit_cmd.add_argument("--offline-mock", action="store_true", help="Use local MockCortensorRouter")
    audit_cmd.add_argument("--write-report", action="store_true")
    audit_cmd.add_argument("--allow-write", action="store_true")
    audit_cmd.add_argument("--report-dir", default=None, help="Directory for poi-audit-report.md (defaults to temp dir)")
    audit_cmd.add_argument("--bundle-out", default=None)

    stream_cmd = sub.add_parser("stream-demo", help="Run APIRuntime.submit_turn() streaming demo.")
    stream_cmd.add_argument("--offline-mock", action="store_true", default=True)
    stream_cmd.add_argument("--idempotency-key", default="demo-stream-1")
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.getLogger("openminion").setLevel(logging.WARNING)
    logging.getLogger("alembic").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "scan":
        findings = scan_workspace_hygiene(Path(args.workspace))
        payload = {
            "workspace": str(Path(args.workspace).resolve()),
            "hygiene_issue_count": len(findings),
            "findings": [item.model_dump() for item in findings],
        }
        print(json.dumps(payload, indent=2))
        return 0

    if args.command == "probe":
        samples = [
            probe_endpoint(
                endpoint=ep,
                prompt=args.prompt,
                model=args.model,
                session_id=idx,
                api_key=args.api_key,
                expected_keys=args.expect_key,
            )
            for idx, ep in enumerate(args.endpoint, start=1)
        ]
        consensus = compute_consensus(samples)
        print(
            json.dumps(
                {
                    "consensus": consensus.model_dump(),
                    "samples": [s.model_dump() for s in samples],
                },
                indent=2,
            )
        )
        return 0

    if args.command == "audit":
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            bundle_out = Path(args.bundle_out) if args.bundle_out else None
            report_dir = Path(args.report_dir) if args.report_dir else (tmp_path / "reports")
            timeout_s = args.timeout if args.timeout is not None else (30 if args.offline_mock else 180)
            try:
                if args.offline_mock:
                    with MockCortensorRouter() as router:
                        report = run_poi_audit(
                            workspace_dir=Path(args.workspace),
                            state_dir=tmp_path / "state",
                            report_dir=report_dir,
                            provider="cortensor",
                            model=args.model or "gpt-oss-20b",
                            base_url=router.base_v1_url,
                            api_mode="openai_chat",
                            endpoints=args.endpoint or [router.v2_completions_url, router.chat_completions_url],
                            timeout_seconds=timeout_s,
                            write_report=args.write_report,
                            allow_write_approval=args.allow_write,
                            bundle_path=bundle_out,
                        )
                else:
                    report = run_poi_audit(
                        workspace_dir=Path(args.workspace),
                        state_dir=tmp_path / "state",
                        report_dir=report_dir,
                        provider=args.provider,
                        model=args.model,
                        base_url=args.base_url,
                        api_mode=args.api_mode,
                        endpoints=args.endpoint,
                        timeout_seconds=timeout_s,
                        write_report=args.write_report,
                        allow_write_approval=args.allow_write,
                        bundle_path=bundle_out,
                        api_key=os.getenv("CORTENSOR_API_KEY", ""),
                    )
            except (ProviderError, TurnTimeoutError, AgentOutputValidationError) as exc:
                print(json.dumps({"ok": False, "error_type": type(exc).__name__, "message": str(exc)}, indent=2))
                return 1

            print(
                json.dumps(
                    {
                        "verdict": report.verdict.model_dump(),
                        "critic": report.critic.model_dump(),
                        "consensus": report.consensus.model_dump() if report.consensus else None,
                        "session_id": report.session_id,
                        "thread_id": report.thread_id,
                        "critic_thread_id": report.critic_thread_id,
                        "report_path": report.report_path,
                    },
                    indent=2,
                )
            )
            return 0

    if args.command == "stream-demo":
        from cortensor_poi_sentinel.tools import EvidenceLedger, build_sentinel_tools

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ws = tmp_path / "ws"
            ws.mkdir()
            ledger = EvidenceLedger()
            tools_map = build_sentinel_tools(
                workspace_dir=ws,
                report_dir=tmp_path / "reports",
                ledger=ledger,
            )
            with MockCortensorRouter() as router:
                rt = build_isolated_runtime(
                    state_dir=tmp_path / "state",
                    provider="cortensor",
                    base_url=router.base_v1_url,
                    api_mode="openai_chat",
                )
                try:
                    # Register our WRITE_SAFE tool on runtime.tools so submit_turn streams an approval!
                    family = tools_map["write_audit_report"].tool_family_spec()
                    from openminion.modules.tool.framework import derive_tool_specs

                    rt.tools.exposure_service.register_profiles(family.exposure_profiles)
                    for spec in derive_tool_specs(family):
                        spec.prompt_visible_runtime_name = True
                        rt.tools.add(spec)
                    summary = run_streamed_audit(
                        runtime=rt,
                        message="Write the PoI audit report.",
                        session_id="cli-stream-demo",
                        idempotency_key=args.idempotency_key,
                        allowed_tools=["write_audit_report"],
                        forced_tools=["write_audit_report"],
                        approval_decision="allow_once",
                    )
                finally:
                    rt.close()
        print(json.dumps(summary.__dict__, indent=2))
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
