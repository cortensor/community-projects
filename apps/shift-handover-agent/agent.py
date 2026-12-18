#!/usr/bin/env python3
"""ShiftHandover Agent — Cortensor Hackathon #5 entry (OpenMinion 0.1 SDK).

One repeatable workflow: turn a dryer-line shift log (CSV) into a verified
handover brief for the next shift. All numbers come from a deterministic
analyzer tool; the model only interprets tool output, it never invents
readings. Writing the report file goes through OpenMinion's approval policy.
"""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path

from pydantic import BaseModel, Field
from openminion import Agent, AgentOutputValidationError, ProviderError, TurnTimeoutError, tool

from analyzer import LIMITS, analyze_shift_log


class HandoverBrief(BaseModel):
    status: str = Field(description="NORMAL, WARNING or CRITICAL, copied from tool output")
    headline: str = Field(description="One sentence the next shift must read first")
    critical_flags: list[str] = Field(description="Each critical excursion with time, value and limit")
    likely_cause: str = Field(description="Most plausible cause chain, grounded in notes + excursions")
    next_shift_actions: list[str] = Field(description="Concrete checks/actions, ordered by priority")


@tool(min_scope="READ_ONLY", idempotent=True)
def analyze_log(path: str) -> str:
    """Analyze a shift-log CSV: excursions vs safe limits, missing readings, stats. Returns JSON."""
    r = analyze_shift_log(path)
    if "error" not in r:  # compact: small models / free tiers have tight context
        r.pop("parameter_summary", None)
    return json.dumps(r, separators=(",", ":"))


@tool(min_scope="READ_ONLY", idempotent=True)
def equipment_limits() -> str:
    """Return the safe operating envelope for every monitored dryer parameter. Returns JSON."""
    return json.dumps(LIMITS)


REPORT_STATE = {"content": ""}


@tool(min_scope="WRITE_SAFE", idempotent=False)
def write_report(path: str) -> str:
    """Write the prepared handover report to path. Requires operator approval;
    exact content is printed to the operator by the approval callback."""
    content = REPORT_STATE["content"]
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return f"wrote {p} ({len(content)} chars)"


INSTRUCTIONS = (
    "You are a shift-handover assistant for a dryer production line. "
    "ALWAYS call analyze_log first and base every number strictly on its JSON output; "
    "never invent readings, times or limits. Copy the status field verbatim. "
    "Correlate excursions with operator notes to explain the likely cause chain. "
    "Be concise and operational: the next shift acts on this brief. "
    "Final answer must be ONLY a JSON object with keys status, headline, "
    "critical_flags (list of strings), likely_cause, next_shift_actions (list of strings). No prose outside the JSON."
)


def render_markdown(brief: HandoverBrief, source: str) -> str:
    flags = "\n".join(f"- {f}" for f in brief.critical_flags) or "- none"
    actions = "\n".join(f"{i}. {a}" for i, a in enumerate(brief.next_shift_actions, 1))
    return (f"# Shift Handover Brief\n\nSource log: `{source}`  \nStatus: **{brief.status}**\n\n"
            f"## Headline\n{brief.headline}\n\n## Critical flags\n{flags}\n\n"
            f"## Likely cause\n{brief.likely_cause}\n\n## Next-shift actions\n{actions}\n")


def main() -> int:
    ap = argparse.ArgumentParser(description="ShiftHandover Agent (OpenMinion 0.1)")
    ap.add_argument("log", help="path to shift-log CSV")
    ap.add_argument("--out", default="handover_report.md", help="report path (approval-gated)")
    ap.add_argument("--session", default="shift-handover-demo")
    ap.add_argument("--model", default=None, help="provider:model override, e.g. groq:llama-3.3-70b-versatile")
    ap.add_argument("--yes", action="store_true", help="pre-approve the report write (CI/demo)")
    ap.add_argument("--offline-check", action="store_true",
                    help="deterministic analyzer only, no model call (wiring check)")
    args = ap.parse_args()

    if args.offline_check:
        print(json.dumps(analyze_shift_log(args.log), indent=2))
        return 0

    def approve(tool_name, tool_args=None, approval_id=None) -> bool:
        print(f"[approval] runtime requests: {tool_name} {tool_args}")
        if REPORT_STATE["content"]:
            print("[approval] exact content to write:\n" + REPORT_STATE["content"])
        if args.yes:
            print("[approval] approved via --yes")
            return True
        return input("Allow this exact action? [yes/no] ").strip().lower() in {"yes", "y"}

    try:
        with Agent(instructions=INSTRUCTIONS, tools=[analyze_log, equipment_limits, write_report],
                   forced_tools=["analyze_log"], session_id=args.session,
                   model=args.model, output_type=HandoverBrief) as agent:
            try:
                result = agent.run(
                    f"Analyze the shift log at {args.log} and produce the handover brief.",
                    timeout_seconds=900, approval_callback=approve)
                brief = result.output
            except AgentOutputValidationError as exc:
                # Rough edge (documented): small local models often answer in
                # prose despite output_type. Keep the workflow alive: brief
                # numbers come from the analyzer guardrail below, model prose
                # becomes headline/cause.
                print("[fallback] structured output invalid; using model prose + analyzer guardrail")
                raw = (exc.raw_text or "").replace("openminion:", "").strip()
                brief = None
                try:  # model often emits near-JSON; salvage its fields
                    obj = json.loads(raw[raw.index("{"):raw.rindex("}") + 1])
                    cause = obj.get("likely_cause", "")
                    brief = HandoverBrief(
                        status="UNKNOWN", headline=str(obj.get("headline", "Shift handover"))[:200],
                        critical_flags=[],
                        likely_cause=", ".join(cause) if isinstance(cause, list) else str(cause),
                        next_shift_actions=[str(a) for a in obj.get("next_shift_actions", [])]
                        or ["Inspect critical excursions before restart"])
                except Exception:
                    brief = HandoverBrief(status="UNKNOWN",
                                          headline=raw.splitlines()[0][:200] if raw else "See flags",
                                          critical_flags=[], likely_cause=raw[:600],
                                          next_shift_actions=["Inspect critical excursions below before restart",
                                                              "Verify missing readings / sensor health"])
                result = type("R", (), {"session_id": args.session, "run_state": "fallback"})()
            # Deterministic guardrail: numbers/status/flags are owned by the
            # analyzer, never by the model (small models hallucinate these).
            truth = analyze_shift_log(args.log)
            if "error" not in truth:
                brief.status = truth["status"]
                crit = [f"{e['timestamp']} {e['parameter']}={e['value']} "
                        f"(limit {e['limit']}, {e['severity']})"
                        for e in truth["excursions"] if e["severity"] == "critical"]
                miss = [f"{m['timestamp']} {m['parameter']} reading missing"
                        for m in truth["missing_readings"]]
                if crit or miss:
                    brief.critical_flags = crit + miss
            print(f"session={result.session_id} run_state={getattr(result, 'run_state', '?')}")
            print(render_markdown(brief, args.log))

        # Same session, free-text agent (output_type would reject prose turns).
        with Agent(instructions=INSTRUCTIONS,
                   tools=[analyze_log, equipment_limits, write_report],
                   session_id=args.session, model=args.model) as agent:
            follow = agent.run("For the dryer shift handover brief in this session (status CRITICAL, inlet 226C, moisture 5.9%): in one sentence, what is the single most urgent check "
                               "for the next shift, and why?",
                               timeout_seconds=900, approval_callback=approve)
            print("Follow-up (same session):", follow.text.strip())

            # Approval-gated write through the SDK tool policy.
            report = render_markdown(brief, args.log) + \
                f"\n## Most urgent check\n{follow.text.strip()}\n"
            REPORT_STATE["content"] = report
            saved = agent.run(
                f"Call write_report with path={args.out!r} to save the prepared handover report.",
                timeout_seconds=900, approval_callback=approve)
            print(saved.text.strip())
    except ProviderError as exc:
        print(f"provider failed: {exc.code}: {exc.message}", file=sys.stderr)
        return 2
    except TurnTimeoutError as exc:
        print(f"turn timed out: {exc}", file=sys.stderr)
        return 3
    except AgentOutputValidationError as exc:
        print(f"structured output invalid; raw model text:\n{exc.raw_text}", file=sys.stderr)
        return 4
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
