"""Command-line interface for minion-guard."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
import tempfile

from minion_guard.agent import collect_runtime_diagnostics, run_live_audit
from minion_guard.config import resolve_provider_settings
from minion_guard.tools import audit_secrets_impl, inspect_config_impl, probe_endpoint_impl, scan_workspace_impl


def _default_skills_dir() -> Path | None:
    cand = Path(__file__).resolve().parents[2] / "skills"
    return cand if cand.exists() else None


def _cmd_doctor(args: argparse.Namespace) -> int:
    settings = resolve_provider_settings(args.provider, model=args.model, base_url=args.base_url)
    with tempfile.TemporaryDirectory() as tmp:
        report = collect_runtime_diagnostics(
            settings=settings,
            storage_root=Path(tmp),
            skills_dir=_default_skills_dir(),
        )
    if args.probe_url:
        report["endpoint_probe"] = probe_endpoint_impl(args.probe_url)

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"minion-guard doctor (OpenMinion {report['openminion_version']})")
        print(f"  Provider: {report['provider']['provider']} | Model: {report['provider']['model']}")
        print(f"  Endpoint host: {report['provider']['endpoint_host']} | Credentials set: {report['provider']['has_credentials']}")
        print(f"  Built-in tools ready: {report['ready_tools_count']}/{report['builtin_tools_count']}")
        if "endpoint_probe" in report:
            p = report["endpoint_probe"]
            print(f"  Endpoint probe: reachable={p.get('reachable')} status={p.get('status_code', p.get('error'))}")
    return 0


def _cmd_scan_local(args: argparse.Namespace) -> int:
    """Fast deterministic local workspace scan (zero LLM calls)."""
    target = Path(args.target).resolve()
    payload = {
        "layout": scan_workspace_impl(target),
        "secrets": audit_secrets_impl(target),
        "config": inspect_config_impl(target, args.config_path),
    }
    print(json.dumps(payload, indent=2))
    return 0


def _cmd_audit(args: argparse.Namespace) -> int:
    settings = resolve_provider_settings(args.provider, model=args.model, base_url=args.base_url)
    if not settings.has_credentials:
        print(
            f"Missing {settings.api_key_env} for provider {settings.provider!r}. Set env var and retry.",
            file=sys.stderr,
        )
        return 2

    approve_mode = "interactive"
    if args.approve_writes:
        approve_mode = "approve_writes"
    elif args.deny_writes:
        approve_mode = "deny_writes"

    res = run_live_audit(
        target_root=Path(args.target),
        output_root=Path(args.out),
        settings=settings,
        session_id=args.session,
        approve_mode=approve_mode,
        followup=args.followup,
        probe_url=args.probe_url,
        skills_dir=_default_skills_dir(),
    )
    print(json.dumps(asdict(res), indent=2))
    return 0


def _cmd_verify_approval(args: argparse.Namespace) -> int:
    """Run paired deny vs approve live turns to prove OpenMinion ActionPolicy enforcement."""
    settings = resolve_provider_settings(args.provider, model=args.model, base_url=args.base_url)
    if not settings.has_credentials:
        print(
            f"Missing {settings.api_key_env} for provider {settings.provider!r}. Set env var and retry.",
            file=sys.stderr,
        )
        return 2

    out_root = Path(args.out).resolve()
    deny_res = run_live_audit(
        target_root=Path(args.target),
        output_root=out_root / "denied_run",
        settings=settings,
        session_id=f"{args.session}-deny",
        approve_mode="deny_writes",
        followup=False,
        skills_dir=_default_skills_dir(),
    )
    allow_res = run_live_audit(
        target_root=Path(args.target),
        output_root=out_root / "approved_run",
        settings=settings,
        session_id=f"{args.session}-allow",
        approve_mode="approve_writes",
        followup=True,
        skills_dir=_default_skills_dir(),
    )
    summary = {
        "denied_run": {
            "report_written": deny_res.report_path is not None,
            "approvals": deny_res.approval_summary,
        },
        "approved_run": {
            "report_written": allow_res.report_path is not None,
            "turn1_tool_calls": allow_res.turn1_tool_calls,
            "turn2_resume_completed": allow_res.turn2_text is not None,
            "approvals": allow_res.approval_summary,
        },
    }
    summary_path = out_root / "verify_approval_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Create CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="minion-guard",
        description="OpenMinion 0.1.26 builder diagnostics & approval-gated workspace auditor.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_doc = sub.add_parser("doctor", help="Inspect OpenMinion APIRuntime posture and tool readiness.")
    p_doc.add_argument("--provider", default=None, choices=["anthropic", "openai", "cortensor"])
    p_doc.add_argument("--model", default=None)
    p_doc.add_argument("--base-url", default=None)
    p_doc.add_argument("--probe-url", default=None)
    p_doc.add_argument("--json", action="store_true")
    p_doc.set_defaults(func=_cmd_doctor)

    p_scan = sub.add_parser("scan-local", help="Run fast deterministic offline workspace audit tools.")
    p_scan.add_argument("target", nargs="?", default=".")
    p_scan.add_argument("--config-path", default="openminion.yaml")
    p_scan.set_defaults(func=_cmd_scan_local)

    p_audit = sub.add_parser("audit", help="Run real LLM OpenMinion Agent audit with ActionPolicy gating.")
    p_audit.add_argument("target")
    p_audit.add_argument("--out", default="out")
    p_audit.add_argument("--session", default="minion-guard-session")
    p_audit.add_argument("--provider", default=None, choices=["anthropic", "openai", "cortensor"])
    p_audit.add_argument("--model", default=None)
    p_audit.add_argument("--base-url", default=None)
    p_audit.add_argument("--probe-url", default=None)
    p_audit.add_argument("--followup", action="store_true", help="Run Turn 2 via Agent.run(resume=True).")
    g = p_audit.add_mutually_exclusive_group()
    g.add_argument("--approve-writes", action="store_true")
    g.add_argument("--deny-writes", action="store_true")
    p_audit.set_defaults(func=_cmd_audit)

    p_ver = sub.add_parser("verify-approval", help="Run denied vs approved turns proving ActionPolicy blocks writes.")
    p_ver.add_argument("target")
    p_ver.add_argument("--out", default="out_verify")
    p_ver.add_argument("--session", default="verify-gate")
    p_ver.add_argument("--provider", default=None, choices=["anthropic", "openai", "cortensor"])
    p_ver.add_argument("--model", default=None)
    p_ver.add_argument("--base-url", default=None)
    p_ver.set_defaults(func=_cmd_verify_approval)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))
