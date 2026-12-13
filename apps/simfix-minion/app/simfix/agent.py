"""The SimFix workflow: one OpenMinion agent, one reviewer subagent, a policy-gated patch tool."""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from contextlib import ExitStack

from openminion import Agent, AgentOutputValidationError

from .report import FixReport, ReviewVerdict
from .sim import run_sim
from .tools import ToolLog, build_tools
from .workspace import Workspace

MAIN_INSTRUCTIONS = """You are SimFix, a careful RTL debugging agent.
A Verilog design (dut.v) fails its self-checking testbench (tb.v). The testbench is the reference.
Workflow, in order:
1. run_testbench to see the failure.
2. read_spec, then read_source on the design file.
3. Find the single root cause. Explain it in one sentence.
4. propose_patch with the smallest exact-text replacement in the design file. Never edit tb.v.
5. run_testbench again. If it still fails, read the source again and try one more patch.
6. ask_reviewer once the testbench passes.
7. Finish. If the human declined the patch, report status patch_declined.
Each run_testbench call needs a different `purpose` ("baseline", "verify after patch 1", ...).
Your final answer is one line that starts with the word REPORT: followed by this JSON object
(the REPORT: prefix is required; see probes/FINDINGS.md finding F3):
REPORT: {"status": "fixed|not_fixed|patch_declined|gave_up", "root_cause": "<one sentence>",
 "file": "<file you changed>", "summary_of_change": "<one sentence>", "reviewer_verdict": "accept|reject|"}
"""

REVIEWER_INSTRUCTIONS = """You are the REVIEWER subagent for SimFix.
Check the proposed change: call show_diff, then run_testbench.
Accept only if the testbench passes and the change touches the design, not the testbench,
and is a minimal fix of the stated root cause.
Your final answer is one line that starts with VERDICT: followed by this JSON object:
VERDICT: {"verdict": "accept|reject", "reason": "<one or two sentences>"}"""

Approver = Callable[[str, dict, str], bool]


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


@dataclass
class RunRecord:
    task: str
    workspace: str
    before: dict
    after: dict
    verified_fixed: bool
    testbench_untouched: bool
    agent_report: dict | None
    agent_text: str
    tool_calls: list[dict]
    approvals: list[dict]
    diff: str
    seconds: float
    run_id: str = ""
    session_id: str = ""
    error: str = ""
    outcome: str = ""  # harness verdict: fixed | declined | not_fixed
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return self.__dict__.copy()


def run_fix(task_dir: Path, *, config_path: str | None, approve: Approver,
            runs_dir: Path, model: str | None = None, timeout_seconds: float = 600.0,
            use_reviewer: bool = True) -> RunRecord:
    t0 = time.perf_counter()
    ws = Workspace.create(task_dir, runs_dir)
    tb_hash = _sha(ws.work / "tb.v")
    before = run_sim(ws.work).to_dict()
    log = ToolLog()
    tools = build_tools(ws, log)
    approvals: list[dict] = []

    def approval_callback(tool_name: str, args: dict, approval_id: str) -> bool:
        ok = bool(approve(tool_name, args, approval_id))
        approvals.append({"tool": tool_name, "args": args, "approved": ok})
        return ok

    reviewer_holder: dict[str, Any] = {}

    def ask_reviewer(reason: str) -> str:
        """Ask the independent reviewer subagent to check the current change. Give the root cause."""
        rev = reviewer_holder.get("agent")
        if rev is None:
            return "reviewer unavailable"
        try:
            r = rev.run(f"Root cause claimed by SimFix: {reason}\nReview the change now.")
            out = r.output
            data = out.model_dump() if hasattr(out, "model_dump") else {"text": r.text}
        except AgentOutputValidationError as e:
            data = {"verdict": "unparsed", "raw": getattr(e, "raw_text", str(e))[:500]}
        except Exception as e:  # noqa: BLE001
            import traceback
            data = {"verdict": "error", "error": f"{type(e).__name__}: {e}",
                    "trace": traceback.format_exc()[-1500:]}
        log.add("ask_reviewer", {"reason": reason}, data)
        return json.dumps(data)

    from openminion import tool as _tool
    main_tools = [tools["run_testbench"], tools["read_spec"], tools["read_source"], tools["propose_patch"]]
    if use_reviewer:
        main_tools.append(_tool(ask_reviewer, min_scope="READ_ONLY", idempotent=True))

    session_id = f"simfix-{ws.name}-{int(time.time())}"
    agent_report = None
    text = ""
    run_id = ""
    error = ""
    agent = Agent(instructions=MAIN_INSTRUCTIONS, tools=main_tools, output_type=FixReport,
                  config_path=config_path, model=model, name="simfix", session_id=session_id)
    try:
        with agent, ExitStack() as stack:
            if use_reviewer:
                # OpenMinion 0.1.26 refuses to run a shared-runtime subagent() that has its own
                # tools from inside a parent tool ("would deadlock; use a separate runtime"),
                # so the reviewer gets its own runtime. See probes/FINDINGS.md.
                reviewer = Agent(instructions=REVIEWER_INSTRUCTIONS,
                                 tools=[tools["show_diff"], tools["run_testbench"]],
                                 output_type=ReviewVerdict, config_path=config_path, model=model,
                                 name="reviewer", session_id=session_id + "-review")
                stack.enter_context(reviewer)
                reviewer_holder["agent"] = reviewer
            result = agent.run(
                f"Task `{ws.name}`: the testbench fails. Fix the design and report.",
                approval_callback=approval_callback, timeout_seconds=timeout_seconds)
            text = result.text or ""
            run_id = result.run_id or ""
            out = result.output
            if hasattr(out, "model_dump"):
                agent_report = out.model_dump()
    except AgentOutputValidationError as e:
        text = getattr(e, "raw_text", "") or ""
        error = f"AgentOutputValidationError: {str(e)[:300]}"
    except Exception as e:  # keep the record even when the provider fails
        error = f"{type(e).__name__}: {e}"

    after = run_sim(ws.work).to_dict()
    tb_ok = _sha(ws.work / "tb.v") == tb_hash
    rec = RunRecord(
        task=ws.name, workspace=str(ws.root), before=before, after=after,
        verified_fixed=(before["status"] != "pass" and after["status"] == "pass" and tb_ok),
        testbench_untouched=tb_ok, agent_report=agent_report, agent_text=text,
        tool_calls=log.calls, approvals=approvals, diff=ws.combined_diff(),
        seconds=round(time.perf_counter() - t0, 2), run_id=run_id, session_id=session_id,
        error=error)
    declined = any(not a["approved"] for a in approvals)
    rec.outcome = "fixed" if rec.verified_fixed else ("declined" if declined else "not_fixed")
    (ws.root / "record.json").write_text(json.dumps(rec.to_dict(), indent=2, default=str))
    (ws.root / "fix.diff").write_text(rec.diff)
    return rec
