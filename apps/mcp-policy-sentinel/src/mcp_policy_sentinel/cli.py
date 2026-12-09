"""CLI entrypoint for mcp-policy-sentinel."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from openminion import APIRuntime, OpenMinionConfig

from .agent import run_sentinel_workflow
from .scanner import compute_hardened_diff, scan_config_file


def cmd_scan(args: argparse.Namespace) -> int:
    report = scan_config_file(args.config)
    diff = compute_hardened_diff(args.config, max_servers=args.max_servers)
    if args.json:
        print(json.dumps({"report": report, "diff": diff}, indent=2))
        return 0
    print(f"MCP Policy Sentinel — Static Scan ({report['fingerprint']})")
    print(f"  Servers: {report['server_count']} | Tools: ~{report['total_estimated_tools']} | Schema tokens: ~{report['total_estimated_schema_tokens']:,} ({report['context_budget_pct_128k']}% of 128k)")
    print(f"  High-severity findings: {report['high_severity_count']}")
    for f in report["findings"]:
        print(f"    [{f['severity']}] {f['category']}: {f['message']}")
    print(f"\nHardened Preview (keep {len(diff['kept_servers'])} servers -> save ~{diff['tokens_saved']:,} tokens):")
    print(diff["unified_diff"])
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    home_root = Path(args.home_root).resolve() if args.home_root else Path(tempfile.mkdtemp(prefix="mcp-sentinel-"))
    result = run_sentinel_workflow(
        args.config,
        home_root=home_root,
        apply_output=args.apply_output,
        approve_writes=args.approve_write,
        session_id=args.session_id,
        model=args.model,
        base_url=args.base_url,
    )
    if args.evidence_out:
        out_p = Path(args.evidence_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0


def cmd_probe_sdk(_args: argparse.Namespace) -> int:
    """Reproduce concrete OpenMinion 0.1.25 SDK findings offline (zero model calls)."""
    findings: list[dict[str, str]] = []

    # Finding 1: OpenMinionConfig.from_dict accepts empty agents catalog silently,
    # only raising ConfigValidationError later inside APIRuntime.from_config().
    cfg_empty = OpenMinionConfig.from_dict({"providers": {"active": "openai"}})
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp)
        (p / "data").mkdir()
        try:
            APIRuntime.from_config(config=cfg_empty, home_root=p, data_root=p / "data")
            findings.append({"id": "F1_deferred_agents_validation", "reproduced": "false"})
        except Exception as exc:
            findings.append(
                {
                    "id": "F1_deferred_agents_validation",
                    "reproduced": "true",
                    "error_type": type(exc).__name__,
                    "message": str(exc),
                }
            )

    print(json.dumps({"openminion_sdk_probe": findings}, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mcp-policy-sentinel")
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="Run fast offline static MCP security & token-budget scan")
    p_scan.add_argument("config", help="Path to .mcp.json file")
    p_scan.add_argument("--max-servers", type=int, default=3)
    p_scan.add_argument("--json", action="store_true")
    p_scan.set_defaults(func=cmd_scan)

    p_audit = sub.add_parser("audit", help="Run full OpenMinion 0.1.25 multi-turn audit & guarded remediation")
    p_audit.add_argument("config", help="Path to .mcp.json file")
    p_audit.add_argument("--home-root", default=None)
    p_audit.add_argument("--apply-output", default=None)
    p_audit.add_argument("--approve-write", action="store_true")
    p_audit.add_argument("--session-id", default="sentinel-session-1")
    p_audit.add_argument("--model", default=None)
    p_audit.add_argument("--base-url", default=None)
    p_audit.add_argument("--evidence-out", default=None)
    p_audit.set_defaults(func=cmd_audit)

    p_probe = sub.add_parser("probe-sdk", help="Reproduce documented OpenMinion 0.1.25 SDK findings offline")
    p_probe.set_defaults(func=cmd_probe_sdk)

    ns = parser.parse_args(argv)
    return int(ns.func(ns))


if __name__ == "__main__":
    raise SystemExit(main())
