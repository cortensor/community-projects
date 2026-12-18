import importlib
import inspect
import json
import re


def clean(t):
    t = str(t).replace("\r", "")
    t = re.sub(r"[ \t]+", " ", t)
    return t


def emit(cid, claim, text):
    t = clean(text)
    parts = [t[i:i + 190] for i in range(0, len(t), 190)] or [""]
    for i, p in enumerate(parts):
        cid2 = cid if len(parts) == 1 else "%s.%d" % (cid, i)
        print("CHECK " + json.dumps({
            "id": cid2,
            "claim": claim,
            "pass": True,
            "observed": p,
            "bug_specific": False,
            "scope": "here",
        }, ensure_ascii=False))


def emit_src(cid, claim, obj):
    try:
        emit(cid, claim, inspect.getsource(obj))
    except Exception as e:
        emit(cid, claim, "SRC_ERROR %r" % (e,))


def emit_terms(cid, claim, text, terms, radius=340, cap=8):
    for term in terms:
        idx = 0
        n = 0
        while n < cap:
            i = text.lower().find(term.lower(), idx)
            if i < 0:
                break
            emit(cid, claim, "[%s] %s" % (term, text[max(0, i - radius):i + radius]))
            idx = i + len(term)
            n += 1


def mod(name):
    try:
        return importlib.import_module(name)
    except Exception as e:
        emit("moderr", "module import", "%s ERR %r" % (name, e))
        return None


try:
    import openminion
    emit("v", "installed openminion version and path",
         "version=%s file=%s" % (getattr(openminion, "__version__", "?"), getattr(openminion, "__file__", "?")))
except Exception as e:
    emit("v", "installed openminion version and path", "ERR %r" % (e,))

POL = mod("openminion.services.agent.execution.policy")
EXEC = mod("openminion.modules.tool.executor")
BASE = mod("openminion.modules.tool.base")
CONTR = mod("openminion.modules.tool.contracts")
SEC = mod("openminion.modules.policy.runtime.security")
TELSCH = mod("openminion.modules.telemetry.schemas")
TELMETA = mod("openminion.modules.telemetry.trace.metadata")
ERRS = mod("openminion.modules.tool.errors")
RUNTIME = mod("openminion.services.agent.execution.runtime")

if POL is not None:
    emit_src("bpa", "build_policy_adapter source", getattr(POL, "build_policy_adapter", None))
    emit_src("fatc", "filter_allowed_tool_calls source", getattr(POL, "filter_allowed_tool_calls", None))
    emit("poldir", "policy module public names", ",".join(sorted(n for n in dir(POL) if not n.startswith("_"))))

if EXEC is not None:
    emit_src("retr", "record_external_tool_results source", getattr(EXEC, "record_external_tool_results", None))
    emit("execd", "executor module public names", ",".join(sorted(n for n in dir(EXEC) if not n.startswith("_"))))
    try:
        src = inspect.getsource(EXEC)
    except Exception as e:
        src = ""
    emit_terms("execden", "executor source mentions denial classification", src,
               ["denied", "denial", "explicit_den", "state"])

if BASE is not None:
    emit_src("ter", "ToolExecutionResult source", getattr(BASE, "ToolExecutionResult", None))
    emit_src("tec", "ToolExecutionContext source", getattr(BASE, "ToolExecutionContext", None))
    emit("based", "tool.base public names", ",".join(sorted(n for n in dir(BASE) if not n.startswith("_"))))

if CONTR is not None:
    emit_src("ptc", "ProviderToolCall source", getattr(CONTR, "ProviderToolCall", None))
    emit("contrd", "tool.contracts public names", ",".join(sorted(n for n in dir(CONTR) if not n.startswith("_"))))

if SEC is not None:
    emit_src("spe", "SecurityPolicyEngine source", getattr(SEC, "SecurityPolicyEngine", None))
    emit_src("tbp", "ToolBudgetPolicy source", getattr(SEC, "ToolBudgetPolicy", None))
    emit_src("tbs", "ToolBudgetState source", getattr(SEC, "ToolBudgetState", None))
    emit("secd", "security public names", ",".join(sorted(n for n in dir(SEC) if not n.startswith("_"))))
    emit("secupper", "security uppercase constants",
         ",".join(sorted(n for n in dir(SEC) if n.isupper())))
    for nm in ("DENIAL", "DENY", "DENIED", "ERROR", "OK", "STATE", "STATUS"):
        for attr in dir(SEC):
            if nm in attr.upper():
                try:
                    emit("secconst", "security constant", "%s.%s = %r" % (attr, nm, getattr(SEC, attr)))
                except Exception:
                    pass

if TELSCH is not None:
    emit_src("tev", "TelemetryEvent source", getattr(TELSCH, "TelemetryEvent", None))
    emit("teld", "telemetry.schemas public names", ",".join(sorted(n for n in dir(TELSCH) if not n.startswith("_"))))

if TELMETA is not None:
    emit_src("acp", "apply_content_policy source", getattr(TELMETA, "apply_content_policy", None))
    emit("metad", "telemetry.trace.metadata public names",
         ",".join(sorted(n for n in dir(TELMETA) if not n.startswith("_"))))

if ERRS is not None:
    emit("errnames", "tool.errors public names", ",".join(sorted(n for n in dir(ERRS) if not n.startswith("_"))))
    try:
        esrc = inspect.getsource(ERRS)
    except Exception:
        esrc = ""
    emit_terms("errterms", "tool.errors mentions denial", esrc, ["denied", "denial", "permission", "not_allowed"])

if RUNTIME is not None:
    try:
        rsrc = inspect.getsource(RUNTIME)
    except Exception:
        rsrc = ""
    emit_terms("rtctx", "agent execution runtime calls record_external_tool_results", rsrc,
               ["record_external_tool_results", "denied", "tool.call.completed"])

print("DONE")
