import dataclasses
import importlib
import inspect
import json
import re

MISS = dataclasses.MISSING


def emit(cid, claim, text):
    t = re.sub(r"\s+", " ", str(text)).strip() or "(none)"
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": True,
        "observed": t[:185], "bug_specific": False, "scope": "here",
    }, ensure_ascii=False))


seed_err = []
for s in ("openminion.modules.tool.registry", "openminion.modules.tool.executor",
          "openminion.modules.tool", "openminion.modules.tool.base"):
    try:
        importlib.import_module(s)
    except Exception as e:
        seed_err.append("%s:%s" % (s.rsplit(".", 1)[-1], type(e).__name__))


def imp(n):
    try:
        return importlib.import_module(n)
    except Exception:
        return None


BASE = imp("openminion.modules.tool.base")
CONTR = imp("openminion.modules.tool.contracts")
EXEC = imp("openminion.modules.tool.executor")
SEC = imp("openminion.modules.policy.runtime.security")
POL = imp("openminion.services.agent.execution.policy")
TELS = imp("openminion.modules.telemetry.schemas")
TELM = imp("openminion.modules.telemetry.trace.metadata")


def dfields(cls):
    try:
        return ",".join(f.name for f in dataclasses.fields(cls))
    except Exception:
        return "?"


def pnames(f):
    try:
        return ",".join(p.name for p in inspect.signature(f).parameters.values())
    except Exception:
        return "?"


ter = getattr(BASE, "ToolExecutionResult", None) if BASE else None
if ter is None:
    emit("R", "ToolExecutionResult fields (state presence)", "IMPORT_FAIL seeds=%s" % ",".join(seed_err))
else:
    parts = []
    for f in dataclasses.fields(ter):
        if f.default is not MISS and f.default_factory is MISS:
            d = repr(f.default)[:12]
        elif f.default_factory is not MISS:
            d = "DF"
        else:
            d = "REQ"
        parts.append("%s=%s" % (f.name, d))
    parts.sort(key=lambda p: (not p.startswith("state"),))
    emit("R", "ToolExecutionResult fields incl. state default", "TER{" + ",".join(parts) + "}")

if EXEC is None:
    emit("C", "executor state/denied classification lines", "IMPORT_FAIL seeds=%s" % ",".join(seed_err))
else:
    src = inspect.getsource(EXEC)
    lines = src.splitlines()
    fns = []
    for i, ln in enumerate(lines):
        if re.match(r"\s*(async\s+)?def\s", ln):
            fns.append((i, re.sub(r"\(.*", "", ln.strip().split("def ", 1)[-1]).strip()))
    def owner(i):
        name = "?"
        for j, nm in fns:
            if j <= i:
                name = nm
            else:
                break
        return name
    hits = []
    for i, ln in enumerate(lines):
        s = ln.strip().replace('"', "").replace("'", "")
        if re.search(r"\bstate\b|denied", s):
            hits.append((0 if re.search(r"\bstate\b", s) else 1, "L%d@%s:%s" % (i + 1, owner(i), s)))
    hits.sort(key=lambda t: t[0])
    emit("C", "executor source lines assigning state / naming denied codes",
         " ".join(h[1] for h in hits))

retr = getattr(EXEC, "record_external_tool_results", None) if EXEC else None
if retr is None:
    emit("S", "record_external_tool_results signature", "MISSING")
else:
    ps = list(inspect.signature(retr).parameters.values())
    emit("S", "record_external_tool_results parameters",
         "retr(" + ",".join("%s=%s" % (p.name, "REQ" if p.default is p.empty else repr(p.default)[:10])
                            for p in ps) + ")")

bpa = getattr(POL, "build_policy_adapter", None) if POL else None
fatc = getattr(POL, "filter_allowed_tool_calls", None) if POL else None
emit("P", "policy adapter and filter parameter names",
     "bpa(%s) fatc(%s)" % (pnames(bpa) if bpa else "?", pnames(fatc) if fatc else "?"))

spe = getattr(SEC, "SecurityPolicyEngine", None) if SEC else None
emit("E", "security engine, budget policy/state surface",
     "TBS{%s} TBP{%s} SPEinit(%s) SPEmeth{%s}" % (
         dfields(getattr(SEC, "ToolBudgetState", None)) if SEC else "?",
         dfields(getattr(SEC, "ToolBudgetPolicy", None)) if SEC else "?",
         pnames(spe.__init__) if spe else "?",
         ",".join(n for n in dir(spe) if not n.startswith("_") and callable(getattr(spe, n, None)))[:70] if spe else "?"))

tec = getattr(BASE, "ToolExecutionContext", None) if BASE else None
ptc = getattr(CONTR, "ProviderToolCall", None) if CONTR else None
tev = getattr(TELS, "TelemetryEvent", None) if TELS else None
acp = getattr(TELM, "apply_content_policy", None) if TELM else None
emit("X", "tool context, provider call, telemetry event, content policy surface",
     "TEC{%s} PTC{%s} TEv{%s} acp(%s)" % (
         dfields(tec), dfields(ptc), dfields(tev)[:55],
         pnames(acp) if acp else "?"))

print("DONE")
