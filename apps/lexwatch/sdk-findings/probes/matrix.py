"""Probe matrix: one block per SDK building block. Usage: python matrix.py <block> [model]"""
import json, sys, time, traceback, os, tempfile
from pydantic import BaseModel
from openminion import Agent, tool, subagent

BLOCK = sys.argv[1]; MODEL = sys.argv[2] if len(sys.argv) > 2 else None
WRITES, APPROVALS = [], []

@tool(min_scope="READ_ONLY", idempotent=True)
def lookup_law(law_id: str) -> str:
    """Return the status of one Brazilian federal law by id."""
    return f"Lei {law_id}: vigente; última alteração pela Lei nº 14.905, de 28 de junho de 2024"

@tool(min_scope="WRITE_SAFE", idempotent=False)
def save_note(path: str, content: str) -> str:
    """Write a note file to disk."""
    WRITES.append(path)
    with open(path, "w", encoding="utf-8") as f: f.write(content)
    return f"wrote {path}"

class LawStatus(BaseModel):
    law_id: str
    in_force: bool
    last_amended_by: str

def cb(decision):
    def f(tool_name, args, approval_id):
        APPROVALS.append({"tool": tool_name, "args": args, "id": approval_id}); return decision
    return f

def dump(r):
    md = dict(r.metadata or {})
    keep = ["model","llm_calls_count","tool_calls_count","total_input_tokens_used","elapsed_ms","respond_kind","tool_loop_termination_reason","llm_call_counts_by_purpose"]
    return {"text": r.text, "output": repr(getattr(r, "output", None))[:300], "session_id": r.session_id,
            "thread_id": getattr(r, "thread_id", None), "run_id": getattr(r, "run_id", None),
            "meta": {k: md.get(k) for k in keep}}

t0 = time.time(); out = {"block": BLOCK, "model": MODEL}
tmp = tempfile.mkdtemp()
try:
    if BLOCK == "tool":
        with Agent(model=MODEL, instructions="Use lookup_law and answer in one sentence.", tools=[lookup_law], forced_tools=["lookup_law"], session_id="m-tool") as a:
            out["r"] = dump(a.run("Status of law 10406?", timeout_seconds=180))
    elif BLOCK == "typed":
        with Agent(model=MODEL, instructions="Use lookup_law, then answer as JSON.", tools=[lookup_law], output_type=LawStatus, session_id="m-typed") as a:
            r = a.run("Status of law 10406?", timeout_seconds=180); out["r"] = dump(r)
    elif BLOCK in ("approve_deny", "approve_allow"):
        p = os.path.join(tmp, "nota.txt")
        with Agent(model=MODEL, instructions="Use save_note to save exactly what is asked.", tools=[save_note], session_id="m-"+BLOCK) as a:
            out["r"] = dump(a.run(f"Save a note to {p} with content: Art. 1º revogado", timeout_seconds=180, approval_callback=cb(BLOCK=="approve_allow")))
        out["file_exists"] = os.path.exists(p)
    elif BLOCK == "approve_pause":
        p = os.path.join(tmp, "nota.txt")
        with Agent(model=MODEL, instructions="Use save_note to save exactly what is asked.", tools=[save_note], session_id="m-pause") as a:
            r1 = a.run(f"Save a note to {p} with content: Art. 1º revogado", timeout_seconds=180)
            out["r1"] = dump(r1); out["exists_after_pause"] = os.path.exists(p)
            r2 = a.run("yes", thread_id=r1.thread_id, timeout_seconds=180)
            out["r2"] = dump(r2); out["exists_after_yes"] = os.path.exists(p)
    elif BLOCK == "mem_write":
        with Agent(model=MODEL, instructions="Remember facts the user gives you.", session_id="m-mem") as a:
            out["r"] = dump(a.run("Remember: the Código Civil guide was last checked on 2026-12-17, hash ab12.", timeout_seconds=180))
    elif BLOCK == "mem_read":
        with Agent(model=MODEL, instructions="Answer from what you remember.", session_id="m-mem") as a:
            out["r"] = dump(a.run("When was the Código Civil guide last checked, and which hash?", timeout_seconds=180))
    elif BLOCK == "subagent":
        with Agent(model=MODEL, name="coordinator", tools=[lookup_law]) as parent:
            child = subagent(parent, name="checker", instructions="Use lookup_law and report in one sentence.", tools=[lookup_law], timeout_seconds=180)
            r = child.run("Status of law 10406?"); out["r"] = dump(r)
    else:
        raise SystemExit("unknown block")
except Exception as e:
    out["error"] = f"{type(e).__name__}: {e}"[:1500]; out["tb"] = traceback.format_exc()[-1500:]
out["approvals"] = APPROVALS; out["writes"] = WRITES; out["secs"] = round(time.time()-t0, 1)
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
