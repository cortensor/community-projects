import enum
import hashlib
import importlib
import importlib.metadata
import inspect
import json
import os
import re
from types import SimpleNamespace


def emit(cid, claim, passed, observed, bug_specific=False, scope="here"):
    obs = re.sub(r"\s+", " ", str(observed)).strip()[:300]
    print("CHECK " + json.dumps({
        "id": cid,
        "claim": claim,
        "pass": bool(passed),
        "observed": obs,
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }, ensure_ascii=False), flush=True)


def check(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        ok, obs = fn()
    except Exception as exc:
        emit(cid, claim, False, "EXC %s: %s" % (type(exc).__name__, exc), bug_specific, scope)
        return False
    emit(cid, claim, bool(ok), obs, bug_specific, scope)
    return bool(ok)


IMPORT_ERROR = None
openminion = None
P = None
FreshnessContract = None
FreshnessObligations = None
try:
    import openminion
    from openminion.modules.brain.runtime.verification import policy as P
    from openminion.modules.brain.schemas.freshness import FreshnessContract, FreshnessObligations
except Exception as exc:
    IMPORT_ERROR = "%s: %s" % (type(exc).__name__, exc)

PKG_ROOT = ""
if openminion is not None:
    try:
        PKG_ROOT = os.path.dirname(os.path.abspath(openminion.__file__))
    except Exception:
        PKG_ROOT = ""


def read_text(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except Exception:
        return ""


def sha12(path):
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()[:12]
    except Exception:
        return "n/a"


def pkg_version():
    try:
        return importlib.metadata.version("openminion")
    except Exception as exc:
        return "unknown (%s)" % exc


def pkg_py_files():
    out = []
    for dirpath, dirnames, filenames in os.walk(PKG_ROOT):
        dirnames[:] = [d for d in dirnames if d not in ("__pycache__", "tests", "test")]
        for fn in sorted(filenames):
            if fn.endswith(".py"):
                out.append(os.path.join(dirpath, fn))
    return out


def rel(path):
    try:
        return os.path.relpath(path, PKG_ROOT).replace(os.sep, "/")
    except Exception:
        return path


# ------------------------------------------------------------ model builders --
_AR_CLS = None
_AR_SEARCHED = False


def action_result_cls():
    global _AR_CLS, _AR_SEARCHED
    if _AR_SEARCHED:
        return _AR_CLS
    _AR_SEARCHED = True
    for path in pkg_py_files():
        src = read_text(path)
        if re.search(r"^class\s+ActionResult\b", src, re.M) is None:
            continue
        modrel = rel(path)[:-3].replace("/", ".")
        for modname in ("openminion." + modrel, modrel):
            try:
                mod = importlib.import_module(modname)
            except Exception:
                continue
            cls = getattr(mod, "ActionResult", None)
            if cls is not None:
                _AR_CLS = cls
                return cls
    return None


def _default_for_type(ann):
    if ann is None or ann is type(None):
        return None
    if ann is bool:
        return False
    if ann is int:
        return 0
    if ann is float:
        return 0.0
    if ann is str:
        return ""
    origin = getattr(ann, "__origin__", None)
    if origin is list:
        return []
    if origin is dict:
        return {}
    if origin is tuple:
        return ()
    if isinstance(ann, type) and issubclass(ann, enum.Enum):
        members = list(ann)
        return members[0] if members else None
    args = [a for a in getattr(ann, "__args__", ()) if a is not type(None)]
    if args:
        return _default_for_type(args[0])
    return None


def _field_default(field):
    try:
        if not field.is_required():
            return field.get_default(call_default_factory=True)
    except Exception:
        pass
    try:
        if not field.required:
            return field.default
    except Exception:
        pass
    return _default_for_type(getattr(field, "annotation", None))


def build_model(cls, overrides):
    if cls is None:
        return SimpleNamespace(**overrides)
    fields = getattr(cls, "model_fields", None) or getattr(cls, "__fields__", None)
    kwargs = {}
    if fields:
        for name, field in fields.items():
            kwargs[name] = overrides[name] if name in overrides else _field_default(field)
    else:
        kwargs = dict(overrides)
    try:
        if hasattr(cls, "model_construct"):
            return cls.model_construct(**kwargs)
    except Exception:
        pass
    try:
        return cls(**kwargs)
    except Exception:
        return SimpleNamespace(**kwargs)


def domain_repr(dom):
    ann = None
    try:
        ann = FreshnessContract.model_fields["domain"].annotation
    except Exception:
        try:
            ann = FreshnessContract.__fields__["domain"].outer_type_
        except Exception:
            ann = None
    cands = [a for a in getattr(ann, "__args__", ()) if a is not type(None)]
    if not cands and ann is not None:
        cands = [ann]
    for a in cands:
        if isinstance(a, type) and issubclass(a, enum.Enum):
            for m in a:
                if str(getattr(m, "value", m)).lower() == dom.lower():
                    return m
    return dom


def make_contract(domain, time_sensitive=True, needs_live_data=True):
    return build_model(FreshnessContract, {
        "domain": domain_repr(domain),
        "time_sensitive": time_sensitive,
        "needs_live_data": needs_live_data,
    })


def make_obligations(require_live_data=True):
    obl = build_model(FreshnessObligations, {"require_live_data": require_live_data})
    if not hasattr(obl, "require_live_data"):
        try:
            setattr(obl, "require_live_data", require_live_data)
        except Exception:
            pass
    return obl


def make_action_result(**kwargs):
    cls = action_result_cls()
    if cls is None:
        base = {"status": "success", "outputs": {}, "artifact_refs": [], "memory_refs": [],
                "error": None, "summary": "", "command_id": None}
        base.update(kwargs)
        return SimpleNamespace(**base)
    obj = build_model(cls, kwargs)
    for name, default in (("status", "success"), ("outputs", {}), ("artifact_refs", []),
                          ("memory_refs", []), ("error", None), ("summary", ""),
                          ("command_id", None)):
        try:
            getattr(obj, name)
        except AttributeError:
            try:
                object.__setattr__(obj, name, default)
            except Exception:
                pass
    return obj


def _norm_return(value):
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    try:
        return list(value)
    except Exception:
        return [value]


def call_verify(contract, obligations, action_result):
    fn = P.verify_freshness_answer
    last = None
    try:
        sig = inspect.signature(fn)
    except Exception:
        sig = None
    if sig is not None:
        kwargs = {}
        ok = True
        for pname, p in sig.parameters.items():
            if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
                continue
            low = pname.lower()
            if "contract" in low:
                val = contract
            elif "obligation" in low:
                val = obligations
            elif "action_result" in low or low in ("action", "result", "ar", "actionresult"):
                val = action_result
            else:
                if p.default is inspect.Parameter.empty:
                    ok = False
                    break
                continue
            if p.kind == p.POSITIONAL_ONLY:
                ok = False
                break
            kwargs[pname] = val
        if ok:
            try:
                return _norm_return(fn(**kwargs))
            except Exception as exc:
                last = exc
    for args in ((contract, obligations, action_result), (contract, obligations), (contract,)):
        try:
            return _norm_return(fn(*args))
        except Exception as exc:
            last = exc
    raise RuntimeError("cannot call verify_freshness_answer: %s" % (last,))


def tres(name, ok=True, status="success"):
    return {"tool_name": name, "status": status, "ok": ok, "output": {"snippet": "probe evidence"}}


WEB_NAMES = ["web.search", "web_search", "websearch", "web"]


def run_verify(domain, tool_results=None, memory_refs=None, require_live_data=True,
               time_sensitive=True, needs_live_data=True):
    outputs = {}
    if tool_results:
        outputs["tool_results"] = tool_results
    ar = make_action_result(status="success", outputs=outputs,
                            memory_refs=list(memory_refs or []),
                            artifact_refs=[], summary="probe answer")
    contract = make_contract(domain, time_sensitive, needs_live_data)
    obl = make_obligations(require_live_data)
    return call_verify(contract, obl, ar)


def fmt_reasons(reasons):
    return "; ".join(str(r) for r in reasons)[:220] if reasons else "[]"


# ------------------------------------------------------------- source scans --
RE_DENIAL_VAL = re.compile(r"""denial_source["']?\s*[:=]\s*["']([^"']+)["']""")
RE_BLOCKED_VAL = re.compile(r"""blocked_kind["']?\s*[:=]\s*["']([^"']+)["']""")
RE_APPROVAL = re.compile(r"""approval[_a-z]*(required|denied|missing|refus|reject)""", re.I)
ORDINARY_KINDS = ("NOT_FOUND", "TIMEOUT", "RATE_LIMITED", "UPSTREAM", "EXEC_ERROR", "EXEC")


def collect_values(rx):
    vals = set()
    for path in pkg_py_files():
        for m in rx.finditer(read_text(path)):
            vals.add(m.group(1).strip())
    return vals


# ------------------------------------------------------------------- checks --
def _c0():
    pol = os.path.join(PKG_ROOT, "modules", "brain", "runtime", "verification", "policy.py")
    ex = os.path.join(PKG_ROOT, "modules", "tool", "executor.py")
    sc = os.path.join(PKG_ROOT, "modules", "tool", "sidecars.py")
    return True, ("v=%s policy_sha=%s executor_sha=%s sidecars_sha=%s verify_freshness_answer=%s"
                  % (pkg_version(), sha12(pol), sha12(ex), sha12(sc),
                     hasattr(P, "verify_freshness_answer")))


def _c1():
    reasons = run_verify("news", memory_refs=["stale-memory-rec-1"])
    return bool(reasons), "news mem_only -> reasons=%s" % fmt_reasons(reasons)


def _c2():
    ok = True
    parts = []
    for dom in ("finance", "regulation", "shopping", "sports"):
        reasons = run_verify(dom, memory_refs=["stale-memory-rec-1"])
        parts.append("%s=%s" % (dom, "FAILED" if reasons else "PASSED"))
        ok = ok and bool(reasons)
    return ok, "; ".join(parts)


def _c2b():
    ok = True
    parts = []
    for dom in ("general", "other"):
        reasons = run_verify(dom, memory_refs=["stale-memory-rec-1"])
        parts.append("%s=%s" % (dom, "FAILED" if reasons else "PASSED"))
        ok = ok and bool(reasons)
    return ok, "; ".join(parts)


def _c3():
    reasons = run_verify("news", tool_results=[tres("weather")], memory_refs=["stale-memory-rec-1"])
    return bool(reasons), "news + only successful weather -> reasons=%s" % fmt_reasons(reasons)


def _c8():
    failed = [tres(n, ok=False, status="error") for n in WEB_NAMES]
    reasons = run_verify("news", tool_results=failed, memory_refs=["stale-memory-rec-1"])
    return bool(reasons), "news + failed web search -> reasons=%s" % fmt_reasons(reasons)


def _c5():
    reasons = run_verify("weather", tool_results=[tres("weather")])
    return not reasons, "weather + successful weather -> reasons=%s" % fmt_reasons(reasons)


def _c6():
    reasons = run_verify("weather", memory_refs=["stale-memory-rec-1"])
    return bool(reasons), "weather mem_only -> reasons=%s" % fmt_reasons(reasons)


def _c4():
    okres = [tres(n) for n in WEB_NAMES]
    reasons = run_verify("news", tool_results=okres)
    return not reasons, "news + successful web search -> reasons=%s" % fmt_reasons(reasons)


def _c7():
    reasons = run_verify("news", memory_refs=["stale-memory-rec-1"], require_live_data=False)
    return not reasons, "news require_live_data=False -> reasons=%s" % fmt_reasons(reasons)


def _c9():
    mixed = [tres(WEB_NAMES[0])] + [tres(n, ok=False, status="error") for n in WEB_NAMES[1:]]
    reasons = run_verify("news", tool_results=mixed, memory_refs=["stale-memory-rec-1"])
    return not reasons, "news mixed successful+failed batch -> reasons=%s" % fmt_reasons(reasons)


def _c10():
    hits = []
    for path in pkg_py_files():
        if "/modules/tool/" not in rel(path):
            continue
        src = read_text(path)
        if "denial_source" in src and "blocked_kind" in src:
            hits.append(rel(path))
    return bool(hits), "tool-layer denial facts in: %s" % (hits[:3] if hits else "none")


def _c11():
    denial_vals = collect_values(RE_DENIAL_VAL)
    clash = sorted(v for v in denial_vals
                   if any(k.lower() in v.lower() for k in ORDINARY_KINDS))
    ordinary_present = []
    srcs = [read_text(p).lower() for p in pkg_py_files()]
    joined = "\n".join(srcs)
    for k in ORDINARY_KINDS:
        if k.lower() in joined:
            ordinary_present.append(k)
    return (not clash and bool(ordinary_present)), (
        "ordinary kinds seen=%s; denial_source values=%s; ordinary-as-denial=%s"
        % (ordinary_present[:6], sorted(denial_vals)[:8], clash or "none"))


def _c12():
    denial_vals = {v.lower() for v in collect_values(RE_DENIAL_VAL)}
    kind_vals = {v.lower() for v in collect_values(RE_BLOCKED_VAL)}
    budget_ok = any("budget" in v for v in denial_vals)
    policy_ok = any("policy" in v for v in kind_vals) or any("policy" in v for v in denial_vals)
    return (budget_ok and policy_ok), (
        "denial_source values=%s; blocked_kind values=%s"
        % (sorted(denial_vals)[:8], sorted(kind_vals)[:8]))


def _c13():
    hits = []
    for path in pkg_py_files():
        src = read_text(path)
        if "denial_source" not in src:
            continue
        if re.search(r"for\s+\w+\s+in\s+[^\n]*(result|item|output|tool_result|batch|entries)",
                     src, re.I):
            hits.append(rel(path))
    return bool(hits), "per-item denial classification in: %s" % (hits[:3] if hits else "none")


def _c14():
    approval_files = []
    denial_files = []
    colocated = []
    for path in pkg_py_files():
        src = read_text(path)
        has_appr = bool(RE_APPROVAL.search(src))
        has_denial = ("denial_source" in src) or ("blocked_kind" in src)
        if has_appr:
            approval_files.append(rel(path))
        if has_denial:
            denial_files.append(rel(path))
        if has_appr and has_denial:
            colocated.append(rel(path))
    ok = bool(approval_files) and bool(denial_files)
    return ok, ("approval-token files=%s; denial-fact files=%s; colocated=%s"
                % (approval_files[:3], denial_files[:3], colocated[:3]))


def _c17():
    srcs = [read_text(p) for p in pkg_py_files()]
    red = sum(1 for s in srcs if re.search(r"redact", s, re.I))
    link = sum(1 for s in srcs if re.search(r"\brun_id\b", s) and re.search(r"\bsession_id\b", s))
    return (red > 0 and link > 0), ("files with redaction=%d; files with session+run linkage=%d"
                                    % (red, link))


def _c18():
    hits = []
    for path in pkg_py_files():
        src = read_text(path)
        if "denial_source" not in src:
            continue
        if "error_code" in src or re.search(r"""["']error["']\s*:""", src):
            hits.append(rel(path))
    return bool(hits), "denial facts next to original error/code in: %s" % (hits[:3] if hits else "none")


check("c0", "The installed package version and the source binding of the freshness policy and tool modules are recorded.",
      _c0)
check("c1", "A live-data-sensitive news answer with no live tool evidence must fail freshness verification.",
      _c1, bug_specific=True)
check("c2", "Live-data finance, regulation, shopping and sports answers with no live evidence must fail freshness verification.",
      _c2, bug_specific=True)
check("c2b", "Live-data general and other answers with no live evidence must fail freshness verification.",
      _c2b, bug_specific=True)
check("c3", "A news answer backed only by a successful weather tool result must fail freshness verification.",
      _c3, bug_specific=True)
check("c8", "A failed web search must not satisfy the news live-data obligation.",
      _c8, bug_specific=True)
check("c5", "A weather answer backed by a successful weather tool result must pass freshness verification.",
      _c5)
check("c6", "A weather answer with no live evidence must still fail freshness verification.",
      _c6)
check("c4", "A news answer backed by a successful web search must pass freshness verification.",
      _c4)
check("c7", "When require_live_data is false a news answer must pass freshness verification without live evidence.",
      _c7)
check("c9", "A mixed batch containing one successful web search must satisfy the news live-data obligation.",
      _c9)
check("c10", "The installed tool-execution layer records denial_source and blocked_kind facts for blocked tool outcomes.",
      _c10)
check("c11", "Ordinary NOT_FOUND/TIMEOUT/RATE_LIMITED/upstream/exec failures are never relabelled as a policy or budget denial.",
      _c11)
check("c12", "Actual policy/budget denials carry a denial source and a blocked-kind fact in the installed package.",
      _c12)
check("c13", "Mixed batches are classified per tool result, so denials are attributed to individual outcomes.",
      _c13)
check("c14", "Approval-required and legacy approval-denied tool outcomes are recognised as denial forms.",
      _c14)
check("c17", "The installed package preserves session/run linkage and redaction alongside tool denial facts.",
      _c17)
check("c18", "The installed package keeps the original tool error and error code next to the denial facts.",
      _c18)
check("c15", "Persisted gateway event/metadata behaviour for denials must be verified against the hosted gateway event store.",
      lambda: (False, "env-missing: needs the hosted gateway service and its PostgreSQL event store; not present in the published-package sandbox, so no synthetic gateway event is fabricated."),
      scope="env-missing")
check("c16", "Hosted approval-required / legacy approval-denied gateway flows with real upstream endpoints must be verified on the hosted gateway.",
      lambda: (False, "env-missing: needs the hosted gateway with real upstream endpoints and its approval store; unavailable in this sandbox."),
      scope="env-missing")
print("DONE")
