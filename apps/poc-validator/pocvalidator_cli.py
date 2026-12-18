#!/usr/bin/env python3
"""PoC Validator CLI (thin prototype).

Usage:
  python -m pocvalidator_cli --report demo/report_xss.md --poc demo/poc_xss.py \
      --target http://127.0.0.1:18099

The demo target (vuln_app.py) must be running on the target port first.
The operator approves the PoC run when the SDK asks.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from pocvalidator import validate  # noqa: E402


def approve(tool_name, args, approval_id) -> bool:
    """SDK 0.1.22 calls the callback as (tool_name, args, approval_id)."""
    print("\n[approval requested]")
    print(f"tool={tool_name} id={approval_id} args={str(args)[:600]}")
    answer = input("Allow this exact action? [yes/no] ").strip().lower()
    return answer in ("yes", "y")


def main() -> int:
    parser = argparse.ArgumentParser(description="PoC Validator — check a bug report's PoC")
    parser.add_argument("--report", required=True, help="vulnerability report (markdown)")
    parser.add_argument("--poc", required=True, help="PoC script (python, takes target URL as argv[1])")
    parser.add_argument("--target", required=True, help="target base URL, e.g. http://127.0.0.1:18099")
    parser.add_argument("--session", default="pocvalidator-demo", help="session id")
    args = parser.parse_args()

    result = validate(Path(args.report).resolve(), Path(args.poc).resolve(), args.target, args.session, approve)
    if not result.get("ok"):
        print("FAILED:", result.get("error"))
        return 1
    v = result["verdict"]
    print(f"\nClaim: {v.claim}")
    print(f"Severity (model-proposed): {v.severity}")
    print(f"Model verdict: {v.verdict}")
    print(f"App check (expected effect in PoC output): {result['app_check']}")
    if result.get("used_fallback"):
        print("Note: model verdict was not parseable JSON; deterministic report-marker fallback used.")
    if not result.get("model_agrees", True):
        print("Note: model verdict disagreed with the app check — app check wins.")
    print("--- PoC output ---")
    print(result["observed"][:1500])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
