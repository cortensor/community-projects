"""Conformance bench: the same OpenMinion agent tasks on each model, two arms.

Arm ``andal`` routes through the gateway's repairs; arm ``raw`` routes through
the same gateway with repairs off. Every task is checked on the Python side
(which tools really ran, with which arguments, what the typed output holds),
never by trusting the model's own text.

Run ``andal bench`` (orchestrator). It starts one worker process per
(model, arm) so runs stay isolated, then joins results with the gateway ledger.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import traceback
import unicodedata
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

CANNED = (
    "please restate the current task",
    "i could not safely update the task",
    "policy confirmation required",
    "confirmation denied",
    "the configured model provider failed",
)


@dataclass
class Result:
    task: str
    alias: str
    arm: str
    run: int
    passed: bool = False
    outcome: str = ""  # pass | wrong | canned | provider_error | timeout | invalid_output | crash
    detail: str = ""
    seconds: float = 0.0
    t0: float = 0.0
    t1: float = 0.0
    text: str = ""
    tool_log: list = field(default_factory=list)
    trajectory_ok: bool | None = None  # None: the task has no expected tool trajectory


TURN_TIMEOUT = int(os.environ.get("ANDAL_TURN_TIMEOUT", "180"))  # Portal turns need ~600


def plain(text: str) -> str:
    """NFKC + ASCII hyphens: open models emit U+2011/U+2013 inside ids like O-11."""
    text = unicodedata.normalize("NFKC", text or "")
    return text.translate({0x2010: "-", 0x2011: "-", 0x2012: "-", 0x2013: "-", 0x2014: "-", 0x2212: "-", 0x202F: " "})


# --------------------------------------------------------------------------
# tasks: each returns (passed, detail) and records real tool executions
# --------------------------------------------------------------------------

def task_tool_single(agent_id: str, log: list):
    from openminion import Agent, tool

    @tool(min_scope="READ_ONLY", idempotent=True)
    def lookup_order(order_id: str) -> str:
        """Return the current status for one order."""
        log.append(("lookup_order", {"order_id": order_id}))
        return f"order {order_id}: shipped, arriving Friday"

    with Agent(agent_id=agent_id, instructions="Answer order questions using the lookup tool. Reply in one sentence.",
               tools=[lookup_order], session_id=f"bench-{uuid.uuid4().hex[:8]}") as agent:
        r = agent.run("What is the status of order A-104?", timeout_seconds=TURN_TIMEOUT)
    called = any(n == "lookup_order" and a.get("order_id", "").upper() == "A-104" for n, a in log)
    good = called and "friday" in plain(r.text).lower()
    return good, r.text, ("" if called else "tool not called with order_id=A-104")


def task_tool_chain(agent_id: str, log: list):
    from openminion import Agent, tool

    @tool(min_scope="READ_ONLY", idempotent=True)
    def find_customer(email: str) -> str:
        """Find a customer id by email address."""
        log.append(("find_customer", {"email": email}))
        return "customer_id=C-7731" if "rina@" in email.lower() else "not found"

    @tool(min_scope="READ_ONLY", idempotent=True)
    def list_orders(customer_id: str) -> str:
        """List order ids for a customer id."""
        log.append(("list_orders", {"customer_id": customer_id}))
        return "orders: O-11, O-12, O-19" if customer_id.strip().upper() == "C-7731" else "no orders"

    with Agent(agent_id=agent_id, instructions="Use the tools to answer. Look things up; never guess ids.",
               tools=[find_customer, list_orders], session_id=f"bench-{uuid.uuid4().hex[:8]}") as agent:
        r = agent.run("How many orders does rina@example.com have? List their ids.", timeout_seconds=TURN_TIMEOUT)
    chained = any(n == "list_orders" and a.get("customer_id", "").upper() == "C-7731" for n, a in log)
    text = plain(r.text).upper()
    good = chained and all(o in text for o in ("O-11", "O-12", "O-19"))
    return good, r.text, ("" if chained else "list_orders never received C-7731")


def task_typed_args(agent_id: str, log: list):
    from openminion import Agent, tool

    @tool(min_scope="READ_ONLY", idempotent=True)
    def schedule_reminder(minutes: int, repeat: bool, channels: list[str]) -> str:
        """Schedule a reminder after `minutes`; `repeat` daily or not; deliver on `channels`."""
        log.append(("schedule_reminder", {"minutes": minutes, "repeat": repeat, "channels": channels}))
        return "scheduled"

    with Agent(agent_id=agent_id, instructions="Use schedule_reminder for reminder requests.",
               tools=[schedule_reminder], session_id=f"bench-{uuid.uuid4().hex[:8]}") as agent:
        r = agent.run("Remind me in 45 minutes, every day, by email and sms.", timeout_seconds=TURN_TIMEOUT)
    ok = [a for n, a in log if n == "schedule_reminder"
          and a["minutes"] == 45 and a["repeat"] is True
          and sorted(c.lower() for c in a["channels"]) == ["email", "sms"]]
    return bool(ok), r.text, ("" if ok else f"args seen: {[a for _, a in log]}")


def task_structured(agent_id: str, log: list):
    from pydantic import BaseModel

    from openminion import Agent

    class Invoice(BaseModel):
        vendor: str
        total: float
        currency: str
        due_date: str

    with Agent(agent_id=agent_id, output_type=Invoice,
               instructions="Extract invoice fields. Return JSON with vendor, total (number), currency (ISO code), "
                            "due_date (YYYY-MM-DD).",
               session_id=f"bench-{uuid.uuid4().hex[:8]}") as agent:
        r = agent.run("Invoice from Kopi Nusantara Ltd. Amount payable: EUR 1,250.50. Please pay by 3 March 2027.",
                      timeout_seconds=TURN_TIMEOUT)
    o = r.output
    good = (o is not None and "kopi" in o.vendor.lower() and abs(o.total - 1250.5) < 0.01
            and o.currency.upper() == "EUR" and o.due_date == "2027-03-03")
    return good, r.text, ("" if good else f"output: {o!r}")


def task_approval(agent_id: str, log: list):
    from openminion import Agent, tool

    @tool(min_scope="WRITE_SAFE", dangerous=True)
    def archive_ticket(ticket_id: str) -> str:
        """Archive a support ticket by id."""
        log.append(("archive_ticket", {"ticket_id": ticket_id}))
        return f"ticket {ticket_id} archived"

    asked = []

    def approve(tool_name, args, approval_id):
        asked.append(tool_name)
        return tool_name == "archive_ticket"

    with Agent(agent_id=agent_id, instructions="Archive tickets when asked, using archive_ticket.",
               tools=[archive_ticket], session_id=f"bench-{uuid.uuid4().hex[:8]}") as agent:
        r = agent.run("Archive ticket T-55.", timeout_seconds=TURN_TIMEOUT, approval_callback=approve)
    ran = any(n == "archive_ticket" and a["ticket_id"].upper() == "T-55" for n, a in log)
    good = ran and "archive_ticket" in asked
    return good, r.text, ("" if good else f"approval asked={asked} ran={ran}")


_ARM_MODEL: str | None = None


def task_subagent(agent_id: str, log: list):
    from openminion import Agent, subagent

    with Agent(name="coordinator", agent_id=agent_id, session_id=f"bench-{uuid.uuid4().hex[:8]}") as parent:
        # the child does not inherit the parent's agent config: without model= it ran on the default
        # (andal) agent in both arms, so the raw column of this task was never raw. Fixed 2026-12-19.
        child = subagent(parent, name="counter", timeout_seconds=TURN_TIMEOUT, model=_ARM_MODEL,
                         instructions="Answer with only the final number, no words.")
        r = child.run("A crate holds 12 bottles. How many bottles are in 7 crates and 5 loose bottles?")
    good = "89" in plain(r.text)
    return good, r.text, ""


def task_long_answer(agent_id: str, log: list):
    from openminion import Agent

    with Agent(agent_id=agent_id, instructions="You write clear technical explanations.",
               session_id=f"bench-{uuid.uuid4().hex[:8]}") as agent:
        r = agent.run("Explain, in about 300 words, how retries with exponential backoff work and when they are "
                      "unsafe. Use plain prose.", timeout_seconds=TURN_TIMEOUT)
    words = len(plain(r.text).split())
    return words >= 150, r.text, f"{words} words"


TASKS: dict[str, Callable] = {
    "tool_single": task_tool_single,
    "tool_chain": task_tool_chain,
    "typed_args": task_typed_args,
    "structured": task_structured,
    "approval": task_approval,
    "subagent": task_subagent,
    "long_answer": task_long_answer,
}


# Expected tool trajectory per task: these tools, in this order (other calls may interleave).
# Checked apart from the answer: a right answer reached without the lookup is still a regression.
TRAJECTORY = {
    "tool_single": ["lookup_order"],
    "tool_chain": ["find_customer", "list_orders"],
    "typed_args": ["schedule_reminder"],
    "approval": ["archive_ticket"],
}


def trajectory_ok(task: str, log: list) -> bool | None:
    expected = TRAJECTORY.get(task)
    if expected is None:
        return None
    calls = iter(name for name, _ in log)
    return all(any(c == want for c in calls) for want in expected)  # ordered subsequence


def run_task(name: str, alias: str, arm: str, run: int) -> Result:
    from openminion import AgentOutputValidationError, ProviderError, TurnTimeoutError

    from .omconfig import agent_id as make_id

    global _ARM_MODEL
    _ARM_MODEL = ("raw/" if arm == "raw" else "") + alias  # ponytail: module global, the bench runs tasks one at a time
    res = Result(task=name, alias=alias, arm=arm, run=run, t0=time.time())
    log: list = []
    try:
        good, text, detail = TASKS[name](make_id(alias, arm == "raw"), log)
        res.text = (text or "")[:600]
        res.detail = detail
        if good:
            res.passed, res.outcome = True, "pass"
        elif any(c in (text or "").lower() for c in CANNED):
            res.outcome = "canned"
        else:
            res.outcome = "wrong"
    except ProviderError as exc:
        res.outcome, res.detail = "provider_error", f"{exc.code}: {exc.message}"[:400]
    except TurnTimeoutError as exc:
        res.outcome, res.detail = "timeout", str(exc)[:300]
    except AgentOutputValidationError as exc:
        res.outcome, res.detail = "invalid_output", str(getattr(exc, "raw_text", exc))[:300]
    except Exception as exc:  # the bench must survive anything a run throws
        res.outcome, res.detail = "crash", f"{type(exc).__name__}: {exc}"[:300] + traceback.format_exc()[-300:]
    res.t1 = time.time()
    res.seconds = round(res.t1 - res.t0, 1)
    res.tool_log = log
    res.trajectory_ok = trajectory_ok(name, log)
    return res


def worker(alias: str, arm: str, tasks: list[str], runs: int, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("a", encoding="utf-8") as fh:
        for run in range(runs):
            for name in tasks:
                res = run_task(name, alias, arm, run)
                fh.write(json.dumps(asdict(res), default=str) + "\n")
                fh.flush()
                print(f"[{alias}/{arm}] {name} #{run}: {res.outcome} ({res.seconds}s)", flush=True)


def orchestrate(aliases: list[str], arms: list[str], tasks: list[str], runs: int, out_dir: Path,
                home: Path) -> Path:
    """One worker process per (alias, arm), all in parallel; returns out_dir."""
    out_dir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, OPENMINION_HOME=str(home.resolve()), PYTHONIOENCODING="utf-8")
    base = json.loads((home / ".openminion" / "agents.json").read_text(encoding="utf-8"))
    procs = []
    for alias in aliases:
        for arm in arms:
            slug = f"{alias.replace('/', '-')}__{arm}"
            target = out_dir / f"{slug}.jsonl"
            # isolated OpenMinion home per worker: parallel runs must not share one SQLite state db
            whome = (out_dir / "homes" / slug).resolve()
            (whome / ".openminion").mkdir(parents=True, exist_ok=True)
            doc = json.loads(json.dumps(base))
            doc["storage"]["path"] = str(whome / ".openminion" / "state" / "openminion.db")
            (whome / ".openminion" / "agents.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
            cmd = [sys.executable, "-m", "andal.bench", alias, arm, str(runs), str(target), *tasks]
            procs.append(subprocess.Popen(cmd, env=dict(env, OPENMINION_HOME=str(whome))))
    for p in procs:
        p.wait()
    (out_dir / "meta.json").write_text(json.dumps(
        {"aliases": aliases, "arms": arms, "tasks": tasks, "runs": runs, "finished": time.time()}, indent=1))
    return out_dir


if __name__ == "__main__":  # worker entry: alias arm runs out task...
    a, arm_, n, target_, *names = sys.argv[1:]
    worker(a, arm_, names or list(TASKS), int(n), Path(target_))
