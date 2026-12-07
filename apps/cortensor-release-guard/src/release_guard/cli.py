"""CLI entrypoint for Cortensor Release Guard."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from release_guard.auditor import gate_exit_code, run_release_audit


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="release-guard",
        description="Deterministic Evidence-Gated Release Audit Agent built on OpenMinion 0.1",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    audit_p = sub.add_parser("audit", help="Audit a repository and apply deterministic gatekeeper")
    audit_p.add_argument("repo", type=Path, help="Target repository path")
    audit_p.add_argument(
        "--provider",
        choices=["echo", "ollama", "cortensor-portal", "cortensor-router"],
        default="ollama",
        help="Model provider backend",
    )
    audit_p.add_argument("--model", default=None, help="Override model id")
    audit_p.add_argument("--base-url", default=None, help="Override provider base URL")
    audit_p.add_argument("--home-root", type=Path, default=None, help="OpenMinion state root")
    audit_p.add_argument("--tag", default="v0.1.0", help="Release tag being audited")
    audit_p.add_argument("--deny-seal", action="store_true", help="Deny approval callback for write seal")
    audit_p.add_argument("--prompt", default=None, help="Custom audit prompt or echo JSON payload")
    audit_p.add_argument("--prompt-file", type=Path, default=None, help="UTF-8 file containing audit prompt or JSON payload")
    audit_p.add_argument("--timeout", type=float, default=90.0, help="Turn timeout in seconds")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "audit":
        if args.prompt_file is not None:
            prompt = args.prompt_file.read_text(encoding="utf-8")
        else:
            prompt = args.prompt or (
                f"Inspect repository {args.repo.resolve().name} for release {args.tag}. "
                "Verify key Python classes/functions and CLI flags with read-only tools, "
                "call emit_release_seal, and output structured AuditReport JSON."
            )
        result = run_release_audit(
            args.repo,
            prompt,
            home_root=args.home_root,
            provider=args.provider,
            model=args.model,
            base_url=args.base_url,
            approve_seal=not args.deny_seal,
            timeout_seconds=args.timeout,
        )
        print(result.model_dump_json(indent=2))
        return gate_exit_code(result)
    return 1


if __name__ == "__main__":
    sys.exit(main())
