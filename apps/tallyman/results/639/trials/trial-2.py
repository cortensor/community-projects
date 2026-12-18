import importlib
import inspect
import json
import os
import re


def emit(cid, claim, text, width=1150):
    t = re.sub(r"\s+", " ", str(text)).strip()
    if not t:
        t = "(empty)"
    parts = [t[i:i + width] for i in range(0, len(t), width)] or ["(empty)"]
    for i, p in enumerate(parts):
        print("CHECK " + json.dumps({
            "id": cid if len(parts) == 1 else "%s.%d" % (cid, i),
            "claim": claim,
            "pass": True,
            "observed": p,
            "bug_specific": False,
            "scope": "here",
        }, ensure_ascii=False))


def mod(name):
    try:
        return importlib.import_module(name)
    except Exception as e:
        emit("moderr", "import", "%s ERR %r" % (name, e))
        return None


def flat(obj):
    try:
        return str(inspect.signature(obj))
    except Exception as e:
        return "sig_err:%r" % (e,)


def fields(obj):
    try:
        import dataclasses
        return ",".join("%s:%s" % (f.name, f.type) for f in dataclasses.fields(obj))
    except Exception:
        try:
            return ",".join("%s:%s" % (p.name, p.annotation) for p in inspect.signature(obj).parameters.values())
        except Exception as e:
            return "fld_err:%r" % (e,)


def msrc(m):
    try:
        return inspect.getsource(m)
    except Exception:
        return ""


def hits(m, pattern, cap=60):
    rx = re.compile(pattern, re.I)
    out = []
    for i, line in enumerate(msrc(m).splitlines(), 1):
        s = line.strip()
        if s and rx.search(s):
            out.append("L%d %s" % (i, s))
        if len(out) >= cap:
            break
    return out


POL = mod("openminion.services.agent.execution.policy")
EXEC = mod("openminion.modules.tool.executor")
BASE = mod("openminion.modules.tool.base")
CONTR = mod("openminion.modules.tool.contracts")
SEC = mod("openminion.modules.policy.runtime.security")
TELSCH = mod("openminion.modules.telemetry.schemas")
TELMETA = mod("openminion.modules.telemetry.trace.metadata")
ERRS = mod("openminion.modules.tool.errors")
RT = mod("openminion.services.agent.execution.runtime")

blob1 = []
for nm, o in (("fatc", getattr(POL, "filter_allowed_tool_calls", None)),
              ("bpa", getattr(POL, "build_policy_adapter", None)),
              ("retr", getattr(EXEC, "record_external_tool_results", None)),
              ("acp", getattr(TELMETA, "apply_content_policy", None))):
    if o is not None:
        blob1.append("%s=%s" % (nm, flat(o)))
for nm, o in (("TER", getattr(BASE, "ToolExecutionResult", None)),
              ("TEC", getattr(BASE, "ToolExecutionContext", None)),
              ("PTC", getattr(CONTR, "ProviderToolCall", None)),
              ("TBS", getattr(SEC, "ToolBudgetState", None)),
              ("TBP", getattr(SEC, "ToolBudgetPolicy", None)),
              ("TEv", getattr(TELSCH, "TelemetryEvent", None))):
    if o is not None:
        blob1.append("%s{%s}" % (nm, fields(o)))
if SEC is not None and hasattr(SEC, "SecurityPolicyEngine"):
    blob1.append("SPEinit=%s" % flat(SEC.SecurityPolicyEngine.__init__))
emit("api", "key API signatures and dataclass fields", " | ".join(blob1))

if EXEC is not None:
    emit("exec", "executor denial/state source lines", "\n".join(hits(EXEC, r"deni|state|status")) or "(none)")
if POL is not None:
    emit("pol", "policy denial/state source lines", "\n".join(hits(POL, r"deni|state|status|error_code")) or "(none)")
if RT is not None:
    emit("rt", "runtime denial/state source lines", "\n".join(hits(RT, r"deni|state|status|record_external")) or "(none)")

extra = []
for label, m in (("base", BASE), ("contr", CONTR), ("sec", SEC), ("errs", ERRS)):
    if m is not None:
        hh = hits(m, r"deni|state|status|error_code|facts")
        if hh:
            extra.append("### " + label + "\n" + "\n".join(hh))
emit("aux", "base/contracts/security/errors denial-state lines", "\n".join(extra) or "(none)")

names = []
for label, m in (("exec", EXEC), ("pol", POL), ("sec", SEC), ("base", BASE)):
    if m is not None:
        names.append(label + "=" + ",".join(sorted(n for n in dir(m) if not n.startswith("__"))))
emit("names", "module public names", "\n".join(names))

print("DONE")
