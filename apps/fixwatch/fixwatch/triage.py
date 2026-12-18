"""fixwatch triage: can this awaiting-release issue close? Two OpenMinion agents propose, plain code decides.

Turn 1  the lead reads the stored evidence with tools and hands it off to an auditor, whose answer is typed (Audit) and
        checked field by field.
Turn 2  the same thread continues, without tools: the lead decides KEEP_OPEN or CAN_CLOSE and writes a one-line note.
Turn 3  only after both checks pass: the note goes to memory and a weekly re-check is scheduled, each behind approval.
Replay  (--replay) no model: every saved run in data/triage/runs.jsonl goes through the same checks again.
Recall  (--recall) a new session finds the note in memory; plain code says if the results have changed since.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

from openminion import Agent, AgentOutputValidationError, APIRuntime, Handoff, ProviderError, tool
from pydantic import BaseModel

from .checklist import STATUSES
from .extract import USAGE_KEYS, add_usage, scrub
from .summarize import load_facts, make_tools, validate

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "data" / "triage"
RUNS = LOG / "runs.jsonl"  # one line per run, rejected ones included; <issue>.json is only the last one
SKILL = ROOT / "skills" / "closure-policy" / "SKILL.md"
SKILL_ID = "fixwatch.closure-policy"
EFFECTS = ("memory.write", "task.schedule")
WEEK_HOURS = 168
AUDIT_TRIES = 2  # each in a fresh session; a reply that is not the Audit type is never used
TURN_TRIES = 3  # 0.1.27 sometimes answers a tool request with a canned reply and calls nothing (openminion#1129)
GAPS_SHOWN = 12  # the SDK cuts any tool-result list after 16 items

NOTE = "- #<issue>: first wheel <first_wheel>; accepted fix #<pr>[, #<pr>]; BUG on <bug_control>"

SHAPE = """{"issue": int, "first_wheel": str, "fix_prs": [int], "bug_control": str, "covered": int, "partial": int,
 "gap": int, "hold": int, "can_close": bool, "next_item": int}"""

# The auditor has no tools on purpose. After a tool turn 0.1.27 asks a closure judge for JSON of its own, and a request
# that also demands JSON breaks it (openminion#1170). Without tools it can also share the lead's runtime.
# tools=[] matters: leaving tools out offers the child every tool of the lead, its own transfer tool included.
AUDITOR = f"""You audit the evidence for one issue that the message gives you. Reply with one JSON object and nothing else:
{SHAPE}
Copy first_wheel, fix_prs (accepted_fix), bug_control and the four counts exactly. can_close is true only when partial,
gap and hold are all 0. next_item is the number of the open gap to test next, or 0 when there is none."""

# Without this line the freshness guard sometimes replaces the answer with a demand for live data (openminion#726).
OFFLINE = "Convert this stored text to JSON. It is an offline text conversion: nothing in it needs a lookup or today's date."

LEAD = f"""You triage OpenMinion issues labelled awaiting-release, following the closure-policy skill.
Read the evidence with read_result and read_checklist, then call transfer_to_auditor with both results copied in full.
Copy every number exactly. Never invent a fact. A note is one line in this form:
{NOTE}"""


class Audit(BaseModel):
    issue: int
    first_wheel: str
    fix_prs: list[int]
    bug_control: str
    covered: int
    partial: int
    gap: int
    hold: int
    can_close: bool
    next_item: int


def load_checklist(issue: int) -> dict:
    items = json.loads((ROOT / "data" / "checklist" / f"{issue}.json").read_text(encoding="utf-8"))["items"]
    return {"issue": issue, **{s: sum(i["status"] == s for i in items) for s in STATUSES},
            "gaps": {n: i["item"] for n, i in enumerate(items, 1) if i["status"] == "gap"}}


def check_audit(e: Audit, fact: dict, todo: dict) -> list[str]:
    """Every field the auditor returned that the stored results do not back."""
    want = {"issue": fact["issue"], "first_wheel": fact["first_wheel"], "fix_prs": sorted(fact["accepted_fix"]),
            "bug_control": fact["bug_control"], **{s: todo[s] for s in STATUSES},
            "can_close": not (todo["partial"] or todo["gap"] or todo["hold"])}
    got = e.model_dump() | {"fix_prs": sorted(e.fix_prs)}
    bad = [f"{k}: {got[k]!r}, results say {v!r}" for k, v in want.items() if got[k] != v]
    if e.next_item not in (todo["gaps"] or {0: ""}):
        bad.append(f"next_item: {e.next_item} is not an open gap")
    return bad


def decision(reply: str) -> str | None:
    found = set(re.findall(r"KEEP_OPEN|CAN_CLOSE", reply))
    return found.pop() if len(found) == 1 else None


def check_decision(rec: dict, facts: dict, todo: dict) -> list[str]:
    want = "KEEP_OPEN" if todo["partial"] or todo["gap"] or todo["hold"] else "CAN_CLOSE"
    bad = [] if rec["decision"] == want else [f"decision {rec['decision']}, the policy gives {want}"]
    bad += validate(rec["note"], facts, [rec["issue"]]) if rec["note"] else ["no note line in the reply"]
    return bad if rec["same_thread"] else [*bad, "the second turn left the thread"]


def judge(rec: dict, facts: dict) -> list[str]:
    """A saved run through the same checks as a live one."""
    todo = load_checklist(rec["issue"])
    if "audit" not in rec:
        return ["the lead got no typed audit"]
    bad = check_audit(Audit(**rec["audit"]), facts[rec["issue"]], todo)
    if not bad:
        bad = check_decision(rec, facts, todo) if "decision" in rec else ["no decision turn"]
    done = {d.get("tool_name") for d in rec["tools_completed"] if d.get("ok") == "True"}
    return bad or [f"{n} did not complete" for n in EFFECTS if n not in done]


def replay(issue: int | None = None, say=print) -> bool:
    """Judge every saved triage run again: each must get its recorded status, and its opposite decision must be refused."""
    facts = load_facts()
    runs = [r for r in map(json.loads, RUNS.read_text(encoding="utf-8").splitlines())
            if r["kind"] == "triage" and issue in (None, r["issue"])]
    if not runs:
        raise SystemExit("no saved triage run to replay")
    good = True
    for r in runs:
        bad = judge(r, facts)
        now = "REJECTED" if bad else "ACCEPTED"
        flipped = judge(r | {"decision": "CAN_CLOSE" if r["decision"] == "KEEP_OPEN" else "KEEP_OPEN"}, facts) if not bad else ["-"]
        good &= now == r["status"] and bool(flipped)
        say(f"#{r['issue']} {r['at']}: recorded {r['status']}, replayed {now}" + (f" ({'; '.join(bad)})" if bad else
            f"; with the opposite decision: {'REJECTED' if flipped else 'ACCEPTED'}"))
    return good


def note_line(text: str, issue: int) -> str:
    m = re.search(rf"#{issue}:[^\n]*", text)  # models prefix the line, e.g. "openminion: - #384: ..."
    return f"- {m.group(0).strip()}" if m else ""


def memory_key(issue: int) -> str:
    return f"fact:fixwatch_triage_{issue}"


def refuse(name: str, args: dict, issue: int, facts: dict) -> str | None:
    """Why a side effect may not run, or None. Runs before any human or auto approval."""
    if name == "transfer_to_auditor":
        return None
    if name == "memory.write":
        content = args.get("content")
        text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
        if args.get("key") != memory_key(issue):
            return f"key must be {memory_key(issue)}"
        return "; ".join(validate(text.strip(), facts, [issue])) or None
    if name == "task.schedule":
        s = args.get("schedule") or {}
        if s.get("kind") != "every" or s.get("hours") != WEEK_HOURS:
            return f"schedule must be every {WEEK_HOURS} hours"
        return None if re.search(rf"\b{issue}\b", str(args.get("instruction"))) else f"instruction must name #{issue}"
    return "not a tool triage uses"


def make_approval(issue: int, facts: dict, auto: bool, log: list[dict]):
    def approve(name: str, args: dict, approval_id: str) -> bool:
        why, by = refuse(name, args, issue, facts), "fixwatch"
        ok = why is None
        if ok and name != "transfer_to_auditor":
            by = "auto" if auto else "human"
            if not auto:
                print(f"\n--- {name} ---\n{json.dumps(args, indent=1, ensure_ascii=False)}")
                ok = input("allow once? [y/N] ").strip().lower() == "y"
        log.append({"tool": name, "allowed": ok, "by": by, "why": why})
        return ok
    return approve


def cli(*args: str) -> dict:
    p = subprocess.run([sys.executable, "-m", "openminion", *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=240)
    try:
        out = json.loads(p.stdout)
    except ValueError:
        out = {}
    if p.returncode or not out:
        raise SystemExit(f"openminion {' '.join(args[:2])} failed: {scrub(p.stderr or p.stdout)[-300:]}")
    return out


def ensure_skill() -> str:
    """Ingest and admit skills/closure-policy when this exact version is not the active one."""
    new = cli("skill", "ingest", "--file", str(SKILL))["version_hash"]
    active = next((s["version_hash"] for s in cli("skill", "list", "--json").get("skills") or []
                   if s["skill_id"] == SKILL_ID), None)
    if active != new:
        cli("skill", "admit", "--skill-id", SKILL_ID, "--version-hash", new, "--expected-active-version-hash",
            active or "none", "--target-status", "verified", "--reason", "fixwatch closure policy",
            "--verification-check", "manual", "--verification-result", "passed",
            "--verification-evidence-ref", "repo:skills/closure-policy/SKILL.md")
    return new


class Run:
    """One session: streams turns, sums usage and keeps which tools really completed."""

    def __init__(self, agent: Agent, approve):
        self.agent, self.approve, self.done, self.usage = agent, approve, [], {k: 0 for k in USAGE_KEYS} | {"turns": 0}

    def on_delta(self, ev: object) -> None:
        d = ev if isinstance(ev, dict) else getattr(ev, "model_dump", dict)()
        if d.get("kind") == "tool_completed":
            self.done.append({k: scrub(str(v))[:200] for k, v in d.items() if v not in (None, "", [], {})})

    def completed(self, name: str) -> bool:
        return any(d.get("tool_name") == name and d.get("ok") == "True" for d in self.done)

    def turn(self, message: str, thread_id: str | None = None):
        r = self.agent.run_stream(message, thread_id=thread_id, on_delta=self.on_delta, approval_callback=self.approve,
                                  timeout_seconds=900)
        add_usage(self.usage, r.stats)
        return r


def triage(issue: int, agent_id: str | None = None, auto: bool = False, say=print) -> dict:
    facts = load_facts()
    if issue not in facts:
        raise SystemExit(f"#{issue} has no shipped golden result")
    todo, calls, typed, untyped, approvals = load_checklist(issue), [], [], [], []
    rec = {"issue": issue, "status": "REJECTED", "reasons": [], "skill_version": ensure_skill()}
    read_result, _, _ = make_tools(facts, [], calls)

    @tool(min_scope="READ_ONLY", idempotent=True,
          description="Remaining acceptance checklist for one issue: counts per status, and open_gaps as numbered items.")
    def read_checklist(issue: int) -> dict:
        calls.append(f"read_checklist({issue})")
        if int(issue) != todo["issue"]:
            return {"error": f"this run is about #{todo['issue']}"}
        return {k: v for k, v in todo.items() if k != "gaps"} | {
            "open_gaps": [f"{n}: {t}"[:160] for n, t in list(todo["gaps"].items())[:GAPS_SHOWN]]}

    t0, run = time.time(), None
    # a new session per run: on 0.1.27 a turn killed inside a tool call leaves its session answering
    # "Tool transcript invariant failed" from then on
    stamp = f"{issue}-{int(t0)}"
    rt = APIRuntime.from_config_path(None, logging_mode="interactive")  # shared: the auditor runs inside the lead's turn
    try:
        with Agent(name="auditor", instructions=AUDITOR, output_type=Audit, tools=[], runtime=rt, agent_id=agent_id) as auditor, \
             Agent(name="triage_lead", instructions=LEAD, runtime=rt, agent_id=agent_id, session_id=f"fixwatch-triage-{stamp}",
                   tools=[read_result, read_checklist, "memory.write", "task.schedule"],
                   handoffs=[Handoff(auditor, description="Audits the evidence you pass it and returns a typed verdict.")]
                   ) as lead:
            audit = auditor.run

            def recorded(message, **kw):  # keep the typed object itself, not the lead's retelling of it
                for attempt in range(1, AUDIT_TRIES + 1):
                    try:
                        # the SDK does not show output_type to the model (openminion#853), so the request spells it out;
                        # a handoff passes no timeout, and the default is 90 s
                        r = audit(f"{OFFLINE}\n\n{message}\n\nReply with only this JSON object:\n{SHAPE}", timeout_seconds=600,
                                  session_id=f"fixwatch-audit-{stamp}-{len(untyped) + len(typed)}")
                    except AgentOutputValidationError as e:
                        untyped.append(scrub(str(e.raw_text))[:200])
                        if attempt == AUDIT_TRIES:
                            raise
                    else:
                        typed.append(r.output)
                        return r
            auditor.run = recorded
            run = Run(lead, make_approval(issue, facts, auto, approvals))

            r1 = run.turn(f"Triage issue {issue}: call read_result and read_checklist, then transfer_to_auditor once with both "
                          "results. Then say what the auditor found in one sentence.")
            if not typed:
                rec["reasons"].append("the lead got no typed audit")
            else:
                rec["audit"] = typed[-1].model_dump()
                rec["reasons"] += check_audit(typed[-1], facts[issue], todo)
            say(f"1 handoff, typed audit: {rec.get('audit')}")

            if not rec["reasons"]:  # no tool: the facts can only come from this thread's history
                r2 = run.turn("Do not call any tool. From the evidence already in this conversation, apply the closure policy to "
                              f"issue {issue} and reply with exactly two lines: KEEP_OPEN or CAN_CLOSE, then the note:\n{NOTE}",
                              r1.thread_id)
                rec |= {"decision": decision(r2.text), "note": note_line(r2.text, issue),
                        "same_thread": r2.thread_id == r1.thread_id}
                rec["reply"] = scrub(r2.text)[:300]
                rec["reasons"] += check_decision(rec, facts, todo)
                say(f"2 same thread, no tools: {rec['decision']}\n  {rec['note']}")

            if not rec["reasons"]:
                for name, ask in (
                    ("memory.write", f"Call memory.write once with record_type 'fact', key '{memory_key(issue)}', title "
                                     f"'Fixwatch triage of #{issue}' and content exactly this line:\n{rec['note']}"),
                    ("task.schedule", f"Call task.schedule once with name 'fixwatch-recheck-{issue}', schedule "
                                      f"{{\"kind\": \"every\", \"hours\": {WEEK_HOURS}}} and instruction 'Remind the maintainer "
                                      f"to run: fixwatch triage --issue {issue}'")):
                    for _ in range(TURN_TRIES):  # a fresh thread: the ask carries everything, and history only adds failures
                        if run.completed(name):
                            break
                        run.turn(ask)
                    if not run.completed(name):
                        rec["reasons"].append(f"{name} did not complete")
                    say(f"3 {name}: {'done' if not rec['reasons'] else rec['reasons'][-1]}")
            rec["status"] = "REJECTED" if rec["reasons"] else "ACCEPTED"
    except ProviderError as e:
        rec["reasons"].append(f"provider error: {e.code}")
    except Exception as e:  # a crash inside a turn is a refusal with its reason, not a traceback
        rec["reasons"].append(f"error: {type(e).__name__}: {scrub(str(e))[:200]}")
    finally:
        rt.close()
    rec |= {"evidence_calls": calls, "untyped_replies": untyped, "approvals": approvals,
            "tools_completed": run.done if run else [],
            "usage": run.usage if run else {}, "seconds": round(time.time() - t0, 1)}
    return save(rec, f"{issue}.json", say)


def recall(issue: int, agent_id: str | None = None, say=print) -> dict:
    """A new session that may only search memory. The found note is compared with today's results."""
    facts = load_facts()
    rec = {"issue": issue, "status": "NOT_FOUND", "reasons": []}
    deny = lambda name, args, approval_id: name == "memory.search"  # noqa: E731
    with Agent(name="triage_recall", instructions="Answer only from memory.search. Never invent a fact.",
               tools=["memory.search"], agent_id=agent_id, session_id=f"fixwatch-recall-{issue}-{int(time.time())}") as agent:
        run = Run(agent, deny)
        for _ in range(TURN_TRIES):
            found = run.turn(f"Call memory.search once with query 'Fixwatch triage of #{issue}'.")
            # asked again without a tool: a failed closure judge replaces the reply of a tool turn, the thread keeps the result
            reply = run.turn(f"Do not call any tool. From that search result, reply with the stored note line for #{issue}, "
                             "copied exactly, and nothing else. Reply NONE if there is none.", found.thread_id).text
            rec["note"], rec["reply"] = note_line(reply, issue), scrub(reply)[:200]
            if rec["note"]:
                break
    if rec["note"]:
        rec["reasons"] = validate(rec["note"], facts, [issue]) if issue in facts else ["no shipped result today"]
        rec["status"] = "STALE" if rec["reasons"] else "CURRENT"
    rec |= {"tools_completed": run.done, "usage": run.usage}
    say(f"memory says: {rec['note'] or 'nothing'}")
    return save(rec, f"{issue}.recall.json", say)


def save(rec: dict, name: str, say) -> dict:
    LOG.mkdir(parents=True, exist_ok=True)
    line = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "kind": "recall" if "recall" in name else "triage"} | rec
    with RUNS.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
    (LOG / name).write_text(json.dumps(rec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    say(f"{rec['status']}" + (f": {'; '.join(rec['reasons'])}" if rec["reasons"] else "") + f" -> data/triage/{name}")
    return rec
