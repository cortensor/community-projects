import inspect, json, dataclasses, importlib.metadata as md

def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
          "observed": str(observed)[:300], "bug_specific": bool(bug_specific),
          "scope": scope}, ensure_ascii=False), flush=True)

def chunks(text, n=280):
    text = text or ""
    out = [text[i:i+n] for i in range(0, len(text), n)]
    return out if out else [""]

try:
    import openminion
    v = getattr(openminion, "__version__", None) or md.version("openminion")
    emit("d_version", "installed openminion version", True, v)
except Exception as e:
    emit("d_version", "installed openminion version", False, repr(e))

import openminion.modules.brain.runtime.approval as A
from openminion.modules.brain.runtime.approval.registry import default_criteria_registry
from openminion.modules.brain.runtime.approval.protocol import ApprovalVerdict, ApprovalCriteria
from openminion.modules.brain.runtime.approval.gate import ActionApprovalConfig, gate_destructive_action
from openminion.modules.brain.runtime.approval.llm import LLMActionApprovalVerifier

emit("d_init_doc", "approval package docstring", True, (A.__doc__ or "")[:280])
emit("d_init_all", "approval package exports", True, sorted(getattr(A, "__all__", [])))

def fdesc(cls):
    try:
        parts = []
        for f in dataclasses.fields(cls):
            d = f.default if f.default is not dataclasses.MISSING else (
                f.default_factory() if f.default_factory is not dataclasses.MISSING else "REQ")
            parts.append(f"{f.name}={d!r}")
        return "; ".join(parts)
    except Exception as e:
        return repr(e)

emit("d_cfg", "ActionApprovalConfig fields and defaults", True, fdesc(ActionApprovalConfig))
emit("d_verdict", "ApprovalVerdict fields", True, fdesc(ApprovalVerdict))
emit("d_criteria", "ApprovalCriteria fields", True, fdesc(ApprovalCriteria))
emit("d_verifier", "LLMActionApprovalVerifier fields", True, fdesc(LLMActionApprovalVerifier))
emit("d_verifier_meth", "LLMActionApprovalVerifier methods", True,
     sorted([m for m in dir(LLMActionApprovalVerifier) if not m.startswith("__")]))

try:
    gs = inspect.getsource(gate_destructive_action)
    for i, c in enumerate(chunks(gs)[:6]):
        emit(f"d_gate_src_{i}", "gate_destructive_action source", True, c)
except Exception as e:
    emit("d_gate_src_0", "gate_destructive_action source", False, repr(e))

try:
    ls = inspect.getsource(LLMActionApprovalVerifier)
    for i, c in enumerate(chunks(ls)[:14]):
        emit(f"d_llm_src_{i}", "LLMActionApprovalVerifier source", True, c)
except Exception as e:
    emit("d_llm_src_0", "LLMActionApprovalVerifier source", False, repr(e))

try:
    import openminion.modules.brain.runtime.approval.llm as L
    ms = inspect.getsource(L)
    for i, c in enumerate(chunks(ms)[:14]):
        emit(f"d_llm_mod_{i}", "approval llm module source", True, c)
except Exception as e:
    emit("d_llm_mod_0", "approval llm module source", False, repr(e))

try:
    import openminion.modules.brain.runtime.approval.registry as R
    rs = inspect.getsource(R)
    for i, c in enumerate(chunks(rs)[:8]):
        emit(f"d_reg_src_{i}", "approval registry module source", True, c)
except Exception as e:
    emit("d_reg_src_0", "approval registry module source", False, repr(e))

try:
    import openminion.modules.brain.constants as C
    vals = {n: getattr(C, n) for n in dir(C) if n.startswith("VGD")}
    emit("d_constants", "brain constants VGD_*", True, vals)
except Exception as e:
    emit("d_constants", "brain constants VGD_*", False, repr(e))

reg = default_criteria_registry()
emit("d_reg_dir", "registry public attributes", True, sorted([a for a in dir(reg) if not a.startswith("_")]))
items = None
for attr in ("criteria", "all_criteria", "entries", "all", "list_criteria", "items"):
    if hasattr(reg, attr):
        try:
            cand = getattr(reg, attr)
            cand = cand() if callable(cand) else cand
            cand = list(cand)
            if cand:
                items = cand
                emit("d_reg_attr", "registry criteria container attribute name", True, attr)
                break
        except Exception:
            pass
if items is None:
    emit("d_reg_attr", "registry criteria container attribute name", False, "none of the known attributes yielded criteria")
    items = []
emit("d_reg_count", "number of registered approval criteria", True, len(items))
emit("d_reg_pairs", "registered (tool_id, action) pairs", True,
     [(getattr(i, "tool_id", None), getattr(i, "action", None)) for i in items][:12])

def make_verdict(decision, rationale="stub"):
    try:
        return ApprovalVerdict(decision=decision, rationale=rationale)
    except Exception:
        pass
    try:
        return ApprovalVerdict(decision=decision)
    except Exception:
        pass
    kw = {}
    for f in dataclasses.fields(ApprovalVerdict):
        if f.name in ("decision", "verdict", "result", "outcome"):
            kw[f.name] = decision
        elif "rationale" in f.name or "reason" in f.name:
            kw[f.name] = rationale
        elif f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING:
            kw[f.name] = ""
    return ApprovalVerdict(**kw)

class Stub:
    def __init__(self, decision="approve"):
        self.calls = []
        self.decision = decision
    def verify(self, *a, **k):
        self.calls.append((a, k))
        return make_verdict(self.decision, "stub")

if items:
    it = items[0]
    tid = getattr(it, "tool_id", "x")
    act = getattr(it, "action", "x")
    s1 = Stub("approve")
    try:
        v1 = gate_destructive_action(tool_id=tid, action=act, action_args={}, state={},
                                     verifier=s1, registry=reg,
                                     config=ActionApprovalConfig(enabled=False))
        emit("d_disabled", "disabled gate verdict on first registered criteria", True,
             f"decision={getattr(v1,'decision',None)!r} rationale={getattr(v1,'rationale',None)!r} verifier_calls={len(s1.calls)}")
    except Exception as e:
        emit("d_disabled", "disabled gate verdict on first registered criteria", False, repr(e))
    s2 = Stub("approve")
    try:
        v2 = gate_destructive_action(tool_id=tid, action=act, action_args={}, state={},
                                     verifier=s2, registry=reg,
                                     config=ActionApprovalConfig(enabled=True))
        emit("d_enabled", "enabled gate verdict on first registered criteria", True,
             f"decision={getattr(v2,'decision',None)!r} rationale={getattr(v2,'rationale',None)!r} verifier_calls={len(s2.calls)} kwargs={list(s2.calls[0][1]) if s2.calls else []}")
    except Exception as e:
        emit("d_enabled", "enabled gate verdict on first registered criteria", False, repr(e))

try:
    import openminion.modules.brain.runtime.approval.llm as L2
    src = inspect.getsource(L2)
    emit("d_claude_llm", "llm module mentions hardcoded claude-haiku-3.5", True, "claude-haiku-3.5" in src)
    import openminion.modules.brain.runtime.approval.gate as G2
    gsrc = inspect.getsource(G2)
    emit("d_claude_gate", "gate module mentions hardcoded claude-haiku-3.5", True, "claude-haiku-3.5" in gsrc)
except Exception as e:
    emit("d_claude_llm", "llm module mentions hardcoded claude-haiku-3.5", False, repr(e))

print("DONE", flush=True)
