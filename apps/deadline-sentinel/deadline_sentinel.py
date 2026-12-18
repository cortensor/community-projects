"""DeadlineSentinel: an OpenMinion 0.1 SDK agent for Cortensor Hackathon #5.

Workflow: given a list of hackathon/bounty deadlines, classify urgency,
flag fee/KYC red lines, and emit a prioritised action brief. The agent
runtime (sessions, tools, permissions) is OpenMinion; the deterministic
classification lives in pure functions so it is unit-testable offline.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from datetime import datetime, timezone

try:
    from openminion import Agent, tool
except Exception:  # pragma: no cover - SDK optional for unit tests
    Agent = None  # type: ignore

    def tool(*dargs, **dkwargs):  # type: ignore
        def deco(fn):
            return fn
        return deco


@dataclass
class Opportunity:
    name: str
    prize_usd: float
    deadline_iso: str  # ISO-8601 with offset
    entry_fee_usd: float = 0.0
    kyc_upfront: bool = False
    requires_x_post: bool = False


def classify(opp: Opportunity, now: datetime) -> dict:
    deadline = datetime.fromisoformat(opp.deadline_iso)
    hours_left = (deadline - now).total_seconds() / 3600
    blockers = []
    if opp.entry_fee_usd > 2:
        blockers.append(f"entry fee ${opp.entry_fee_usd:g} exceeds $2 micro-cost line")
    if opp.kyc_upfront:
        blockers.append("upfront KYC required")
    if opp.requires_x_post:
        blockers.append("requires X post (route to creator-ops)")
    if hours_left < 0:
        urgency = "closed"
    elif hours_left <= 24:
        urgency = "critical"
    elif hours_left <= 72:
        urgency = "urgent"
    elif hours_left <= 24 * 14:
        urgency = "soon"
    else:
        urgency = "later"
    # Expected-value proxy: prize discounted by urgency window.
    ev_proxy = opp.prize_usd if not blockers and hours_left > 0 else 0.0
    return {
        **asdict(opp),
        "hours_left": round(hours_left, 1),
        "urgency": urgency,
        "blockers": blockers,
        "actionable": not blockers and hours_left > 0,
        "ev_proxy": ev_proxy,
    }


def build_brief(opps: list[Opportunity], now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    rows = [classify(o, now) for o in opps]
    rows.sort(key=lambda r: (not r["actionable"], r["hours_left"]))
    return {
        "generated_at": now.isoformat(),
        "total": len(rows),
        "actionable": sum(1 for r in rows if r["actionable"]),
        "critical": [r["name"] for r in rows if r["urgency"] == "critical" and r["actionable"]],
        "rows": rows,
    }


@tool(min_scope="READ_ONLY", idempotent=True)
def deadline_brief(opportunities_json: str) -> str:
    """Classify hackathon deadlines and return a prioritised JSON brief."""
    data = json.loads(opportunities_json)
    opps = [Opportunity(**d) for d in data]
    return json.dumps(build_brief(opps), indent=2)


SAMPLE = [
    Opportunity("Cortensor Hackathon #5", 1150, "2026-12-19T15:59:00+08:00"),
    Opportunity("Stellar Hacks: Full Orbit", 10000, "2026-12-30T04:59:00+08:00"),
    Opportunity("Dark Factory", 3500, "2026-12-22T01:00:00+08:00"),
    Opportunity("Paid-subscription prompt battle", 500000,
                "2026-12-17T04:00:00+08:00", entry_fee_usd=19,
                requires_x_post=True),
]


def main(argv: list[str] | None = None) -> None:
    import argparse, pathlib
    ap = argparse.ArgumentParser(description="DeadlineSentinel brief")
    ap.add_argument("--input", help="JSON file: list of opportunity objects")
    ap.add_argument("--no-agent", action="store_true",
                    help="deterministic brief only, skip the OpenMinion agent run")
    args = ap.parse_args(argv)
    opps = SAMPLE
    if args.input:
        opps = [Opportunity(**d) for d in
                json.loads(pathlib.Path(args.input).read_text())]
    print(json.dumps(build_brief(opps), indent=2))
    if Agent is not None and not args.no_agent:
        print("\n--- OpenMinion agent run (echo/demo provider) ---")
        try:
            with Agent(
                instructions="You are DeadlineSentinel. Use the deadline_brief "
                             "tool and summarise what to do first.",
                tools=[deadline_brief],
                session_id="deadline-sentinel-demo",
            ) as agent:
                result = agent.run(
                    "Brief me on these deadlines: "
                    + json.dumps([asdict(o) for o in opps]))
                print(result.text)
                print("session:", result.session_id)
        except Exception as exc:  # provider not configured etc.
            print(f"agent run unavailable: {type(exc).__name__}: {exc}")


if __name__ == "__main__":
    main()
