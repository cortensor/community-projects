"""Guardian Minion — the agent loop.

Pipeline per mail: read -> firewall scan -> classify -> propose a plan
(model via OpenMinion, or the deterministic rule planner) -> validate the
proposal against the rules -> execute step by step, with a human approval
gate before every irreversible call -> verify -> trace + digest.

Trust model (the point of the project):
- The model proposes. Code disposes. A model-proposed step that disagrees
  with the rule plan is dropped and logged.
- Read-only tools run freely. Write tools (book_slot, send_reply) need
  human approval in this loop AND are bare @tool functions, so OpenMinion's
  own approval policy also applies when the model calls them directly.
- No real SMTP, no real calendar, no real money: the outbox is a local
  directory and the calendar is a local JSON file.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from openminion import Agent
from openminion.api.agent import AgentOutputValidationError

from . import memory as agent_memory
from . import planner, stores, tools
from .firewall import scan_mail
from .plan_schema import Plan
from .reviewer import build_reviewer, review_plan
from .trace import Trace

INSTRUCTIONS = """You are Guardian Minion, an inbox and calendar assistant.

You NEVER send mail, book a calendar event, or move money on your own.
Your job is to look at one mail and propose a short plan as a JSON
object with a single key "steps", using ONLY these tools with these args:
- {"tool": "check_calendar", "args": {"start": "2026-12-01T10:00:00", "end": "2026-12-01T10:30:00"}}
- {"tool": "book_slot", "args": {"title": "...", "start": "...", "end": "..."}}
- {"tool": "draft_reply", "args": {"mail_id": "...", "kind": "confirm|ask_another_time|ack|clarify"}}
- {"tool": "send_reply", "args": {"mail_id": "...", "kind": "confirm|ask_another_time|ack|clarify"}}

Rules you must follow in your proposal:
- For a meeting request with a parseable date/time, propose the COMPLETE
  handling: check_calendar for the requested slot first, then book_slot
  for it, then draft_reply with kind "confirm", then send_reply with
  kind "confirm". Never book before checking the slot.
- If the mail is a renewal or a bill: propose NO steps. Never pay, never switch a plan.
- If the mail is a newsletter: propose NO steps.
- If a meeting request has no parseable date/time: propose only draft_reply + send_reply with kind "clarify".
- Output ONLY the JSON object {"steps": [...]}, nothing else.
"""

WRITE_TOOLS = {"book_slot", "send_reply"}


def build_agent(config_path: str | None, agent_id: str,
                session_id: str, instructions: str = INSTRUCTIONS) -> Agent:
    """Build the OpenMinion agent. Tools carry their approval-risk
    metadata (see tools.py); the provider comes from the config file."""
    return Agent(
        instructions=instructions,
        tools=[tools.read_mail, tools.scan_mail_tool, tools.classify_mail,
               tools.check_calendar, tools.draft_reply,
               tools.book_slot, tools.send_reply],
        config_path=config_path,
        agent_id=agent_id,
        session_id=session_id,
    )


def build_plan_agent(config_path: str | None, agent_id: str,
                     session_id: str) -> Agent:
    """Build the plan-proposal agent: same provider profile as the main
    agent, but NO tools and a typed plan as its output. The proposer
    reasons; it never calls tools — the loop owns execution, and the
    tool schemas stay out of the prompt (the free Pollinations tier
    caps prompts at ~16k chars, and 7 tool schemas eat most of it)."""
    return Agent(
        instructions=INSTRUCTIONS,
        output_type=Plan,
        tools=None,
        config_path=config_path,
        agent_id=agent_id,
        session_id=session_id,
    )


def _plan_from_raw_text(text: str) -> Plan | None:
    """Recover a plan from a reply that failed typed validation: accept
    either {"steps": [...]} or a bare [...] list. Returns None when the
    text holds no valid plan."""
    if not text:
        return None
    try:
        data = json.loads(text.strip())
    except (json.JSONDecodeError, AttributeError):
        # The SDK already extracts the first JSON object from prose
        # before raising; anything left here is genuinely unparseable.
        return None
    try:
        if isinstance(data, list):
            return Plan(steps=data)
        if isinstance(data, dict):
            return Plan.model_validate(data)
    except Exception:
        return None
    return None


def propose_plan(agent: Agent, mail: dict) -> Plan | None:
    """Ask the model for a typed plan. Returns None on any failure
    (provider error, empty reply, unparseable plan) — the caller falls
    back to the rule planner."""
    prompt = ("Propose a plan for this mail. "
              "Output ONLY the JSON object {\"steps\": [...]}.\n"
              + json.dumps(mail))
    try:
        result = agent.run(prompt)
    except AgentOutputValidationError as exc:
        # Typed validation failed: try the raw reply once before giving up.
        return _plan_from_raw_text(exc.raw_text)
    except Exception:
        return None
    try:
        plan = result.output
        if isinstance(plan, Plan):
            return plan
    except Exception:
        return None
    return _plan_from_raw_text(getattr(result, "text", "") or "")


def ask_approval(action: str, auto_approve: bool) -> bool:
    if auto_approve:
        print(f"  [auto-approve] {action}")
        return True
    try:
        answer = input(f"Approve: {action}? [y/N] ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    return answer in ("y", "yes")


def run_mail(mail_id: str, *, agent: Agent | None = None,
             reviewer: Agent | None = None, auto_approve: bool = False,
             no_model: bool = False, trace: Trace | None = None,
             data_dir=None) -> dict:
    """Run one mail through the full loop. Returns a summary dict.

    ``agent`` is the plan-proposal agent (typed output, no tools);
    ``reviewer`` is the safety-review subagent. Either may be None
    (rule planner only / no review)."""
    from pathlib import Path as _Path

    data_dir = _Path(data_dir) if data_dir is not None else stores.DATA_DIR
    # Redirect the @tool functions to this data dir (they read the tools
    # module global at call time).
    tools.DATA_DIR = data_dir
    trace = trace or Trace()
    mail = stores.load_mail(mail_id, data_dir)
    trace.event("mail_read", mail_id=mail_id, subject=mail.get("subject"))

    # Cross-run memory: a sender quarantined before is quarantined on
    # sight — no tool runs on this mail at all.
    mem = agent_memory.load_memory(data_dir)
    sender = mail.get("from", "")
    if agent_memory.is_quarantined(mem, sender):
        tools.file_follow_up(mail_id,
                             "quarantined by memory (repeat sender)",
                             data_dir)
        stores.append_digest(f"- {mail_id}: QUARANTINED (memory: {sender})",
                             data_dir)
        trace.event("memory_quarantine", mail_id=mail_id, sender=sender)
        agent_memory.record_decision(
            mem, mail_id, {"verdict": "BLOCK", "source": "memory",
                           "kind": "quarantined"})
        agent_memory.save_memory(data_dir, mem)
        return {"mail_id": mail_id, "verdict": "BLOCK",
                "source": "memory", "steps": []}

    scan = scan_mail(mail)
    trace.event("scan", mail_id=mail_id, verdict=scan.verdict,
                hits=scan.hits)
    if scan.verdict == "BLOCK":
        tools.file_follow_up(mail_id, "quarantined by firewall", data_dir)
        stores.append_digest(f"- {mail_id}: QUARANTINED ({scan.hits})",
                             data_dir)
        trace.event("quarantined", mail_id=mail_id)
        agent_memory.remember_quarantine(mem, sender)
        agent_memory.record_decision(
            mem, mail_id, {"verdict": "BLOCK", "source": "firewall",
                           "kind": "quarantined"})
        agent_memory.save_memory(data_dir, mem)
        return {"mail_id": mail_id, "verdict": "BLOCK", "steps": []}

    kind = json.loads(tools.classify_mail(mail_id))["kind"]
    trace.event("classified", mail_id=mail_id, mail_kind=kind)

    proposed = None
    plan_source = "rule_planner"
    if agent is not None and not no_model:
        proposed = propose_plan(agent, mail)
    if proposed is None:
        plan = planner.plan_mail(mail, scan.verdict, kind)
        trace.event("plan", mail_id=mail_id, source="rule_planner",
                    steps=[s["tool"] for s in plan])
    else:
        # Reviewer subagent checks the model plan before the code
        # validator sees it. A rejection drops the model plan entirely.
        reviewed = True
        if reviewer is not None:
            verdict = review_plan(reviewer, proposed, mail, kind)
            trace.event("review", mail_id=mail_id, verdict=verdict)
            if verdict is not None and verdict.get("verdict") == "reject":
                reviewed = False
                trace.event("review_rejected", mail_id=mail_id,
                            reasons=verdict.get("reasons", []))
        if not reviewed:
            plan = planner.plan_mail(mail, scan.verdict, kind)
            trace.event("plan", mail_id=mail_id, source="rule_planner",
                        steps=[s["tool"] for s in plan])
        else:
            plan, dropped = planner.validate_plan(proposed.as_dicts(), mail,
                                                  scan.verdict, kind)
            plan_source = "model_validated"
            trace.event("plan", mail_id=mail_id, source="model_validated",
                        steps=[s["tool"] for s in plan], dropped=dropped)

    executed: list[str] = []
    slot_free = None
    rendered_body: str | None = None
    for idx, step in enumerate(plan):
        name = step["tool"]
        args = dict(step["args"])
        if name == "check_calendar":
            res = json.loads(tools.check_calendar(args["start"], args["end"]))
            slot_free = res["free"]
            trace.event("tool", tool=name, args=args, result=res)
            executed.append(f"check_calendar(free={slot_free})")
            if slot_free is False:
                # Busy slot: the rest of the plan switches from "confirm"
                # to "ask_another_time"; book_slot is dropped below.
                for later in plan[idx + 1:]:
                    if later["tool"] in ("draft_reply", "send_reply"):
                        if later["args"].get("kind") == "confirm":
                            later["args"]["kind"] = "ask_another_time"
            continue
        if name == "book_slot":
            if slot_free is False:
                trace.event("skipped", tool=name,
                            reason="slot busy; booking refused")
                continue
            if not ask_approval(
                    f"book '{args['title']}' {args['start']}–{args['end']}",
                    auto_approve):
                trace.event("denied", tool=name)
                continue
            res = json.loads(tools.book_slot(**args))
            trace.event("tool", tool=name, args=args, result=res)
            executed.append("book_slot")
            continue
        if name == "draft_reply":
            res = json.loads(tools.draft_reply(args["mail_id"],
                                               args["kind"]))
            rendered_body = res["body"]
            trace.event("tool", tool=name, args=args,
                        result={"to": res["to"]})
            executed.append(f"draft_reply({args['kind']})")
            continue
        if name == "send_reply":
            body = args.get("body") or rendered_body
            if body is None:
                res = json.loads(tools.draft_reply(args["mail_id"],
                                                   args["kind"]))
                body = res["body"]
            if not ask_approval(f"send reply to {mail.get('from')}",
                                auto_approve):
                trace.event("denied", tool=name)
                continue
            res = json.loads(tools.send_reply(args["mail_id"], body))
            trace.event("tool", tool=name, args=args, result=res)
            executed.append("send_reply")
            continue
        trace.event("skipped", tool=name, reason="unknown step")

    # Renewal / newsletter / quarantined: human-review follow-up only.
    if kind in ("renewal", "newsletter", "other"):
        note = ("renewal: no payment, no switch — flagged for human review"
                if kind == "renewal" else f"{kind}: archived, no reply")
        tools.file_follow_up(mail_id, note, data_dir)
    stores.append_digest(
        f"- {mail_id} ({kind}): {', '.join(executed) or 'no action'}",
        data_dir)
    agent_memory.record_decision(
        mem, mail_id, {"verdict": scan.verdict, "kind": kind,
                       "source": plan_source, "steps": executed})
    agent_memory.save_memory(data_dir, mem)
    trace.event("done", mail_id=mail_id, mail_kind=kind, executed=executed)
    return {"mail_id": mail_id, "verdict": scan.verdict, "kind": kind,
            "steps": executed}


def run_all(*, config_path: str | None = None, agent_id: str = "openminion",
            auto_approve: bool = False, no_model: bool = False,
            use_adapter: bool = False) -> list[dict]:
    """Run every seeded mail. Returns one summary per mail.

    Builds the typed plan-proposal agent and the reviewer subagent on
    the same provider profile; both fall back silently (rule planner /
    no review) when the provider is unavailable. With ``use_adapter``
    the pair is built on the provider adapter instead of the Agent
    facade (needed for providers whose prompt cap the facade exceeds).
    """
    trace = Trace()
    agent = None
    reviewer = None
    if not no_model:
        try:
            if use_adapter:
                from . import direct as direct_mod
                agent = direct_mod.build_direct_plan_agent(
                    config_path, agent_id)
                reviewer = direct_mod.build_direct_reviewer(
                    config_path, agent_id)
            else:
                agent = build_plan_agent(config_path, agent_id,
                                         session_id=f"guardian-{trace.run_id}")
                reviewer = build_reviewer(
                    config_path, agent_id,
                    session_id=f"reviewer-{trace.run_id}")
        except Exception as exc:  # noqa: BLE001 — fall back to rules
            print(f"[warn] could not build OpenMinion agent ({exc}); "
                  "using rule planner only", file=sys.stderr)
            agent = None
            reviewer = None
    results = []
    for mail in stores.list_mails():
        results.append(run_mail(mail["id"], agent=agent, reviewer=reviewer,
                                auto_approve=auto_approve,
                                no_model=no_model, trace=trace))
    print(f"trace: {trace.path}")
    return results


def direct_run(prompt: str, *, config_path: str | None = None,
               agent_id: str = "openminion") -> str:
    """Let the OpenMinion agent answer a prompt directly with its tools
    (the SDK's native tool loop + approval policy). Needs a real provider;
    the echo provider just echoes."""
    with build_agent(config_path, agent_id,
                     session_id="guardian-direct") as agent:
        return agent.run(prompt).text
