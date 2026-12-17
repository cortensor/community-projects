"""Demo runner (no model key needed for the offline path).

Runs the same tools the agent would call, in order:
  research_business -> draft_cold_email -> human approval -> save_approved_draft
With a model key configured, the same tools run inside Agent.run instead;
see README.md. Usage:
  /tmp/cortensor-venv/bin/python demo.py            # Dreamboat Salon demo
  /tmp/cortensor-venv/bin/python demo.py --auto-yes # non-interactive (test only)
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from outreach_minion import (  # noqa: E402
    build_agent,
    draft_cold_email,
    research_business,
    save_approved_draft,
)


def _unwrap(value):
    """@tool wrappers may return the raw value or a result object."""
    if isinstance(value, str):
        return value
    for attr in ("output", "result", "value", "text"):
        if hasattr(value, attr):
            return getattr(value, attr)
    return str(value)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--auto-yes", action="store_true")
    args = ap.parse_args()

    agent = build_agent()
    print(f"Agent wired OK: {agent.name} (OpenMinion 0.1.25)")

    research = _unwrap(research_business(
        business_name="Dreamboat Salon",
        trade="hair salon",
        city="Portland",
        url="https://dreamboatsalon.com",
    ))
    print("\n--- research ---")
    print(research)
    data = json.loads(research)
    if data.get("unverified") and not data.get("observation"):
        print("Research failed; not drafting from guesses.")
        return 1

    draft = _unwrap(draft_cold_email(research, style="B"))
    print("\n--- draft (style B, Praise) ---")
    print(json.loads(draft)["body"])
    checks = json.loads(draft)
    print(f"\nword count: {checks['word_count']} | "
          f"hard-rule problems: {checks['hard_rule_problems'] or 'none'}")
    if checks["hard_rule_problems"]:
        print("Draft fails hard rules; fix before approving.")
        return 1

    if args.auto_yes:
        answer = "yes"
    else:
        answer = input("\nApprove this draft to save it? (yes/no): ").strip().lower()
    if answer != "yes":
        print("Not approved — nothing saved. (This is the human-approval gate.)")
        return 0

    out = Path(__file__).parent / "demo-output" / "dreamboat-salon-draft.md"
    print(_unwrap(save_approved_draft(draft, str(out))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
