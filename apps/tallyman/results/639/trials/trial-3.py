import importlib
import inspect
import json
import re


def emit(cid, claim, text, limit=185):
    t = re.sub(r"\s+", " ", str(text)).strip() or "(none)"
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": True,
        "observed": t[:limit], "bug_specific": False, "scope": "here",
    }, ensure_ascii=False))


def m(name):
    return importlib.import_module(name)


EXEC = m("openminion.modules.tool.executor")
src = inspect.getsource(EXEC)
lines = src.splitlines()

states = sorted(set(re.findall(r'\bstate\s*=\s*[\'"]([A-Za-z_]+)[\'"]', src)))
codes = sorted(set(re.findall(r'[\'"]([A-Za-z_]*denied[A-Za-z_]*)[\'"]', src)))
funcs = []
for i, ln in enumerate(lines):
    mm = re.match(r'\s*(?:async\s+)?def\s+(\w+)', ln)
    if mm:
        funcs.append((i, mm.group(1)))
touched = []
for k, (i, name) in enumerate(funcs):
    end = funcs[k + 1][0] if k + 1 < len(funcs) else len(lines)
    body = "\n".join(lines[i:end])
    if re.search(r'\bstate\b|denied', body):
        touched.append(name)
emit("cls", "executor denial state classification surface",
     "states=%s codes=%s fns=%s" % (states, codes, touched))

tok = []
for i, ln in enumerate(lines):
    if re.search(r'\bstate\b\s*=|denied|error_code', ln):
        tok.append("%d:%s" % (i + 1, ln.strip()[:70]))
emit("clslines", "executor source lines about state/denied/error_code", " || ".join(tok))

BASE = m("openminion.modules.tool.base")
try:
    import dataclasses
    terf = ",".join("%s:%s" % (f.name, getattr(f.type, "__name__", str(f.type))) for f in dataclasses.fields(BASE.ToolExecutionResult))
except Exception as e:
    terf = "err:%r" % (e,)
tecf = ""
try:
    import dataclasses
    tecf = ",".join(f.name for f in dataclasses.fields(BASE.ToolExecutionContext))
except Exception as e:
    tecf = "err:%r" % (e,)
emit("ter", "ToolExecutionResult and ToolExecutionContext fields", "TER{%s} TEC{%s}" % (terf, tecf))

retr = getattr(EXEC, "record_external_tool_results", None)
sigp = []
tcall = []
evs = []
if retr is not None:
    sigp = [p.name for p in inspect.signature(retr).parameters.values()]
    rsrc = inspect.getsource(retr)
    first = sigp[0] if sigp else "self"
    tcall = sorted(set(re.findall(r'\b%s\.(\w+)\(' % re.escape(first), rsrc)))
    evs = sorted(set(re.findall(r'[\'"]([a-z_.]*(?:completed|denied|failed))[\'"]', rsrc)))
emit("retr", "record_external_tool_results signature, telemetry calls, event names",
     "retr(%s) tel_calls=%s evts=%s" % (",".join(sigp), tcall, evs))

SEC = m("openminion.modules.policy.runtime.security")
POL = m("openminion.services.agent.execution.policy")
CONTR = m("openminion.modules.tool.contracts")
import dataclasses
try:
    spe = [p.name for p in inspect.signature(SEC.SecurityPolicyEngine.__init__).parameters.values()][1:]
except Exception as e:
    spe = ["err:%r" % (e,)]
tbsf = ",".join(f.name for f in dataclasses.fields(SEC.ToolBudgetState)) if hasattr(SEC.ToolBudgetState, "__dataclass_fields__") else "?"
tbpf = ",".join(f.name for f in dataclasses.fields(SEC.ToolBudgetPolicy)) if hasattr(SEC.ToolBudgetPolicy, "__dataclass_fields__") else "?"
fatc = [p.name for p in inspect.signature(POL.filter_allowed_tool_calls).parameters.values()]
ptcf = ",".join(f.name for f in dataclasses.fields(CONTR.ProviderToolCall)) if hasattr(CONTR.ProviderToolCall, "__dataclass_fields__") else "?"
emit("pol", "policy engine, budget state/policy, filter_allowed_tool_calls, ProviderToolCall",
     "SPE%s TBS{%s} TBP{%s} FATC%s PTC{%s}" % (spe, tbsf, tbpf, fatc, ptcf))

print("DONE")
