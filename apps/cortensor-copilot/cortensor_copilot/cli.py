"""CLI entrypoint for Cortensor Node & Inference Readiness Copilot."""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from .mock_servers import DeterministicOpenAICompatServer, MockCortensorRouterServer
from .tools import inspect_cortensor_config
from .workflow import run_readiness_workflow

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "fixtures"
console = Console()


def run_demo() -> int:
    """Zero-key 1-command deterministic demo exercising 6 OpenMinion 0.1.25 SDK building blocks."""
    tmp = Path(tempfile.mkdtemp(prefix="cortensor_copilot_demo_"))
    try:
        target_cfg = tmp / "target-agents.json"
        shutil.copy2(FIXTURES / "sample-broken-cortensor.json", target_cfg)
        log_path = FIXTURES / "sample-router.log"
        bundle_path = tmp / "incident-memory.json"
        shutil.copy2(FIXTURES / "incident-memory.json", bundle_path)

        with MockCortensorRouterServer() as router_srv:
            with DeterministicOpenAICompatServer(
                target_config_path=str(target_cfg),
                router_url=router_srv.base_url,
                log_path=str(log_path),
                bundle_path=str(bundle_path),
            ) as llm_srv:
                runtime_cfg = tmp / "runtime-agents.json"
                runtime_cfg.write_text(
                    json.dumps({
                        "default_agent": "copilot-sim",
                        "enabled_channels": ["console"],
                        "gateway": {"api_turn_timeout_seconds": 120},
                        "providers": {
                            "openai": {
                                "api_key": "demo-local-key",
                                "base_url": llm_srv.base_url,
                                "model": "cortensor-sim-oss-20b",
                                "timeout_seconds": 60,
                            }
                        },
                        "agents": {
                            "copilot-sim": {
                                "name": "copilot-sim",
                                "provider": "openai",
                                "default_channel": "console",
                            }
                        },
                    }, indent=2),
                    encoding="utf-8",
                )

                summary = run_readiness_workflow(
                    runtime_config_path=str(runtime_cfg),
                    target_config_path=str(target_cfg),
                    router_endpoint_url=f"{router_srv.base_url}/api/v2/completions",
                    router_log_path=str(log_path),
                    incident_bundle_path=str(bundle_path),
                    agent_id="copilot-sim",
                    apply_remediation=True,
                    home_root=tmp / "home",
                    data_root=tmp / "data",
                )

        # Re-audit patched config to verify all critical findings are closed
        post_audit = json.loads(inspect_cortensor_config(str(target_cfg)))

        console.print(Panel.fit(
            f"[bold cyan]Cortensor Node & Inference Readiness Copilot[/bold cyan]\n"
            f"Status: [bold red]{summary.report.status.upper()}[/bold red] -> Post-Patch Findings: [bold green]{post_audit['finding_count']}[/bold green]\n"
            f"Session: {summary.session_id} | Approval Events: {len(summary.approval_events)}",
            title="OpenMinion 0.1.25 Demo Run",
        ))
        tbl = Table(title="Verified Pre-Remediation Audit Findings")
        tbl.add_column("ID", style="cyan")
        tbl.add_column("Severity", style="red")
        tbl.add_column("Summary")
        for f in summary.report.findings:
            tbl.add_row(f.id, f.severity, f.summary)
        console.print(tbl)

        console.print("[bold]Subagent Remediation Priority:[/bold]")
        for step in summary.plan.priority_order:
            console.print(f"  - {step}")
        console.print(f"[bold]Approval Gate Proof:[/bold] {json.dumps(summary.approval_events)}")
        console.print(f"[bold]Post-Remediation Findings:[/bold] {post_audit['finding_count']} (backup created: {target_cfg.with_suffix('.json.bak').exists()})")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def run_live_audit(args: argparse.Namespace) -> int:
    use_proxy = args.compat_proxy or (args.agent == "9router-free")
    summary = run_readiness_workflow(
        runtime_config_path=args.runtime_config,
        target_config_path=args.target_config,
        router_endpoint_url=args.router_url,
        router_log_path=args.log_path,
        incident_bundle_path=args.bundle_path,
        bundle_output_path=args.bundle_out,
        agent_id=args.agent,
        session_id=args.session_id,
        apply_remediation=args.apply,
        allow_fixture_mutation=args.allow_fixture_mutation,
        low_roundtrip=args.low_roundtrip,
        use_compat_proxy=use_proxy,
    )
    print(json.dumps({
        "report": summary.report.model_dump(),
        "plan": summary.plan.model_dump(),
        "approval_events": summary.approval_events,
        "bundle_saved_path": summary.bundle_saved_path,
        "skill_loaded": summary.skill_loaded,
    }, indent=2))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="cortensor-copilot", description="Cortensor Node & Inference Readiness Copilot on OpenMinion 0.1.25")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("demo", help="Run zero-key deterministic end-to-end demo")

    aud = sub.add_parser("audit", help="Run live model-backed audit against a real Cortensor Portal, Router, or OpenAI-compatible cloud profile")
    aud.add_argument("--runtime-config", default=str(ROOT / "configs" / "agents.json"))
    aud.add_argument("--agent", default="cortensor-portal", help="Agent profile in runtime-config (9router-free, cortensor-portal, gemini-free, groq-free, openrouter-free, cortensor-router)")
    aud.add_argument("--target-config", default=str(FIXTURES / "sample-broken-cortensor.json"))
    aud.add_argument("--router-url", default="http://127.0.0.1:8080/api/v2/completions")
    aud.add_argument("--log-path", default=str(FIXTURES / "sample-router.log"))
    aud.add_argument("--bundle-path", default=str(FIXTURES / "incident-memory.json"))
    aud.add_argument("--bundle-out", default=None, help="Output path for updated portable incident bundle (defaults to .cortensor-copilot/incident-memory.json for fixture inputs)")
    aud.add_argument("--session-id", default="cortensor-live-audit")
    aud.add_argument("--low-roundtrip", action="store_true", help="Use composite run_full_readiness_diagnostics tool to cut serial LLM hops")
    aud.add_argument("--compat-proxy", action="store_true", help="Enable OpenAIGatewayCompatProxy (auto-enabled for 9router-free)")
    aud.add_argument("--apply", action="store_true", help="Allow WRITE_SAFE config remediation after approval")
    aud.add_argument("--allow-fixture-mutation", action="store_true", help="Explicitly permit --apply on files under fixtures/")

    args = ap.parse_args()
    if args.cmd == "demo":
        return run_demo()
    return run_live_audit(args)


if __name__ == "__main__":
    raise SystemExit(main())
