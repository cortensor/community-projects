import hashlib
import importlib
import importlib.metadata
import inspect
import json
import os
import re
from types import SimpleNamespace

# ---------------------------------------------------------------- harness ----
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
    except Exception as exc:  # noqa: BLE001
        emit(cid, claim, False, "EXC %s: %s" % (type(exc).__name__, exc), bug_specific, scope)
        return False
    emit(cid, claim, ok, obs, bug_specific, scope)
    return ok


IMPORT_ERROR = None
try:
    import openminion
    from openminion.modules.brain.runtime.verification import policy as P
    from openminion.modules.brain.schemas.freshness import FreshnessContract, FreshnessObligations
except Exception as exc:  # noqa: BLE001
    IMPORT_ERROR = "%s: %s" % (type(exc).__name__, exc)

EX = None
SIDECARS = None
try:
    import openminion.modules.tool.executor as EX  # type: ignore
except Exception:
    EX = None
try:
    import openminion.modules.tool.sidecars as SIDECARS  # type: ignore
except Exception:
    SIDECARS = None

PKG_ROOT = os.path.dirname(openminion.__file__) if IMPORT_ERROR is None else ""


def read(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def sha(path, n=12):
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()[:n]
    except Exception:  # noqa: BLE001
        return "n/a"


# ------------------------------------------------------- freshness target ---
_AR_CLS = None


def find_action_result_cls():
    global _AR_CLS
    if _AR_CLS is not None:
        return _AR_CLS
    for dirpath, _dn, filenames in os.walk(PKG_ROOT):
        for fname in sorted(filenames):
            if not fname.endswith(".py"):
                continue
            path = os.path.join(dirpath, fname)
            try:
                src = read(path)
            except Exception:  # noqa: BLE001
                continue
            if re.search(r"^class\s+ActionResult\b", src, re.M) is None:
                continue
            rel = os.path.relpath(path, PKG_ROOT)[:-3].replace(os.sep, ".")
            for modname in ("openminion." + rel, rel):
                try:
                    mod = importlib.import_module(modname)
                except Exception:  # noqa: BLE001
                    continue
                cls = getattr(mod, "ActionResult", None)
                if cls is not None:
                    _AR_CLS = cls
                    return cls
    return None


def make_action_result(**kwargs):
    cls = find_action_result_cls()
    if cls is None:
        return SimpleNamespace(**kwargs)
    if hasattr(cls, "model_construct"):
        try:
            return cls.model_construct(**kwargs)
        except Exception:  # noqa: BLE001
            pass
    try:
        sig = inspect.signature(cls.__init__)
        allowed = {p.name for p in sig.parameters.values()
                   if p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)}
        return cls(**{k: v for k, v in kwargs.items() if k in allowed})
    except Exception:  # noqa: BLE001
        return SimpleNamespace(**kwargs)


def _default_for_type(ann):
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
    if origin is not None:
        args = [a for a in getattr(ann, "__args__", ()) if a is not type(None)]
        if args:
            return _default_for_type(args[0])
    return None


def _default_for_field(field):
    try:
        if not field.is_required():
            return field.get_default(call_default_factory=True)
    except Exception:  # noqa: BLE001
        pass
    return _default_for_type(field.annotation)


def make_obligations(require_live_data):
    kwargs = {}
    fields = getattr(FreshnessObligations, "model_fields", {})
    for name, field in fields.items():
        kwargs[name] = require_live_data if name == "require_live_data" else _default_for_field(field)
    if "require_live_data" not in fields:
        kwargs["require_live_data"] = require_live_data
    return FreshnessObligations(**kwargs)


def tool_ids():
    return sorted(str(x) for x in (getattr(P, "ALL_MODEL_TOOL_IDS_SET", None) or set()))


def pick_tool(kind):
    ids = tool_ids()
    if kind == "web":
        prefer = [i for i in ids if "web" in i.lower() and "search" in i.lower()]
        if prefer:
            return prefer[0]
        prefer = [i for i in ids if "web" in i.lower()]
        return prefer[0] if prefer else "web.search"
    prefer = [i for i in ids if "weather" in i.lower()]
    return prefer[0] if prefer else "weather"


def tool_item(tool_id, status="success", ok=True):
    return {"tool_name": tool_id, "name": tool_id, "tool": tool_id, "tool_id": tool_id,
            "status": status, "ok": ok, "result": {"items": ["live evidence"], "count": 1}}


def verify(domain, *, outputs=None, memory_refs=None, artifact_refs=None,
           require_live_data=True, needs_live_data=True, time_sensitive=True):
    contract = FreshnessContract(domain=domain, time_sensitive=time_sensitive,
                                 needs_live_data=needs_live_data)
    obligations = make_obligations(require_live_data)
    action_result = make_action_result(
        status="success", outputs=outputs or {},
        memory_refs=list(memory_refs or []), artifact_refs=list(artifact_refs or []))
    reasons = P.verify_freshness_answer(
        contract=contract, obligations=obligations,
        answer="Latest %s update right now." % domain, action_result=action_result)
    return list(reasons or [])


# ------------------------------------------------- denial classification ----
DENIAL_TOKENS = {"policy", "budget", "policy_denied", "approval_required",
                 "approval_denied", "security_deny", "denied", "blocked"}


def is_denial(v):
    if v is None:
        return False
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        return v.strip().lower() in DENIAL_TOKENS
    if isinstance(v, (int, float)):
        return bool(v)
    if isinstance(v, dict):
        for k in ("is_denial", "denied", "is_policy_denial", "blocked", "policy_denied"):
            if k in v:
                return is_denial(v[k])
        if "denial_source" in v or "blocked_kind" in v:
            src = str(v.get("denial_source") or "").strip().lower()
            kind = str(v.get("blocked_kind") or "").strip().lower()
            return src in ("policy", "budget") or kind in (
                "policy_denied", "approval_required", "approval_denied")
        code = str(v.get("error_code") or v.get("reason_code") or "").strip().lower()
        if code:
            return code in DENIAL_TOKENS
        return False
    if isinstance(v, (tuple, list)):
        return any(is_denial(x) for x in v)
    data = getattr(v, "data", None)
    if isinstance(data, dict):
        return is_denial(data)
    err = str(getattr(v, "error", "") or "").strip().lower()
    if err:
        return err in DENIAL_TOKENS
    return False


class _Result(object):
    def __init__(self, payload):
        self.data = dict(payload)
        self.error = payload.get("error", "")
        self.error_code = payload.get("error_code", "")
        self.reason_code = payload.get("reason_code", "")
        self.denial_source = payload.get("denial_source")
        self.blocked_kind = payload.get("blocked_kind")
        self.status = payload.get("status", "error")
        self.ok = payload.get("ok", False)

    def get(self, key, default=None):
        return self.data.get(key, default)


ORDINARY = {
    "not_found": {"error_code": "not_found", "error": "not_found", "status": "error", "ok": False},
    "timeout": {"error_code": "timeout", "error": "timeout", "status": "error", "ok": False},
    "rate_limited": {"error_code": "rate_limited", "error": "rate_limited", "status": "error", "ok": False},
    "upstream_error": {"error_code": "upstream_error", "error": "upstream_error", "status": "error", "ok": False},
    "exec_error": {"error_code": "exec_error", "error": "exec_error", "status": "error", "ok": False},
}
DENIALS = {
    "policy": {"error_code": "policy_denied", "error": "security_deny", "status": "error", "ok": False,
               "denial_source": "policy", "blocked_kind": "policy_denied", "reason_code": "policy_denied"},
    "budget": {"error_code": "tool_budget_cost_exceeded", "error": "tool_budget_cost_exceeded",
               "status": "error", "ok": False, "denial_source": "budget", "blocked_kind": "policy_denied",
               "reason_code": "tool_budget_cost_exceeded"},
    "approval_required": {"error_code": "approval_required", "error": "security_deny", "status": "error",
                          "ok": False, "denial_source": "policy", "blocked_kind": "approval_required",
                          "reason_code": "approval_required"},
}


def find_funcs(path, tokens):
    """Locate functions whose body mentions any of `tokens` (module level or method)."""
    try:
        lines = read(path).splitlines()
    except Exception:  # noqa: BLE001
        return []
    out, seen = [], set()
    for i, line in enumerate(lines):
        if not any(t in line for t in tokens):
            continue
        j = i
        while j >= 0:
            m = re.match(r"^(\s*)def\s+(\w+)\s*\(", lines[j])
            if m:
                indent, fname = m.group(1), m.group(2)
                cls_name = None
                k = j - 1
                while k >= 0:
                    cm = re.match(r"^class\s+(\w+)", lines[k])
                    if cm:
                        cls_name = cm.group(1)
                        break
                    k -= 1
                key = (cls_name, fname)
                if key not in seen:
                    seen.add(key)
                    end = len(lines)
                    for k2 in range(j + 1, len(lines)):
                        l2 = lines[k2]
                        if l2.strip() and not l2.startswith(" " * (len(indent) + 1)):
                            end = k2
                            break
                    out.append({"cls": cls_name, "name": fname, "line": j + 1,
                                "src": "\n".join(lines[j:end])})
                break
            j -= 1
    return out


def _param_value(name, payload, result_obj):
    n = name.lower()
    if n in ("data", "payload", "info", "metadata", "meta", "details", "extra",
             "raw", "body", "event", "context"):
        return payload
    if n in ("result", "tool_result", "exec_result", "execution_result", "outcome"):
        return result_obj
    if n in ("error_code", "code"):
        return payload.get("error_code")
    if n == "reason_code":
        return payload.get("reason_code")
    if n == "reason":
        return payload.get("reason_code") or payload.get("error_code")
    if n in ("source", "denial_source"):
        return payload.get("denial_source")
    if n in ("kind", "blocked_kind", "event_kind"):
        return payload.get("blocked_kind")
    if n == "status":
        return payload.get("status")
    return None


def _callable_variants(module, cand):
    """Yield (label, callable) pairs for a located function."""
    label = "%s.%s" % (cand["cls"] or "", cand["name"])
    if cand["cls"]:
        cls = getattr(module, cand["cls"], None)
        if cls is None:
            return
        fn = getattr(cls, cand["name"], None)
        if fn is None:
            return
        yield label, fn
        try:
            inst = cls()
        except Exception:  # noqa: BLE001
            return
        bound = getattr(inst, cand["name"], None)
        if bound is not None:
            yield label + "(bound)", bound
    else:
        fn = getattr(module, cand["name"], None)
        if fn is not None:
            yield label, fn


def call_classifier(fn, payload):
    result_obj = _Result(payload)
    sig = inspect.signature(fn)
    args, kwargs = [], {}
    for p in sig.parameters.values():
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        if p.name == "self":
            continue
        val = _param_value(p.name, payload, result_obj)
        if val is None and p.default is inspect.Parameter.empty:
            raise RuntimeError("unmappable required param %r" % p.name)
        if p.kind == p.KEYWORD_ONLY:
            if val is not None:
                kwargs[p.name] = val
        else:
            args.append(val)
    out = fn(*args, **kwargs)
    if out is None:
        raise RuntimeError("classifier returned None")
    return out


def find_classifier():
    """Return (label, fn, how) for the denial classifier in the installed package."""
    if EX is None:
        return None
    cands = find_funcs(EX.__file__, ["denial_source", "blocked_kind"])
    cands.sort(key=lambda c: (0 if ("denial_source" in c["src"] and "blocked_kind" in c["src"]) else 1, c["line"]))
    for cand in cands:
        for label, fn in _callable_variants(EX, cand):
            try:
                call_classifier(fn, DENIALS["policy"])
            except Exception:  # noqa: BLE001
                continue
            return label, fn, cand
    if cands:
        return ("%s.%s" % (cands[0]["cls"] or "", cands[0]["name"]), None, cands[0])
    return None


def classify(fn, payload):
    out = call_classifier(fn, payload)
    return is_denial(out), out


# ------------------------------------------------------------- checks -------
def check_c0():
    try:
        version = importlib.metadata.version("openminion")
    except Exception:  # noqa: BLE001
        version = getattr(openminion, "__version__", "unknown")
    policy_file = getattr(P, "__file__", "n/a")
    ex_file = getattr(EX, "__file__", "n/a") if EX is not None else "n/a"
    sc_file = getattr(SIDECARS, "__file__", "n/a") if SIDECARS is not None else "n/a"
    return True, "v=%s verify_freshness_answer@%s policy_sha=%s executor_sha=%s sidecars_sha=%s" % (
        version, os.path.basename(policy_file), sha(policy_file), sha(ex_file), sha(sc_file))


def check_c1():
    reasons = verify("news", memory_refs=["stale-memory-rec-1"])
    return bool(reasons) and any("news" in r.lower() for r in reasons), \
        "news mem_only -> reasons=%s" % (reasons,)


def check_c2():
    parts, ok = [], True
    for domain in ("finance", "regulation", "shopping", "sports"):
        reasons = verify(domain, memory_refs=["stale-memory-rec-1"])
        good = bool(reasons) and any(domain in r.lower() for r in reasons)
        ok = ok and good
        parts.append("%s=%s" % (domain, reasons if reasons else "PASSED"))
    return ok, "fin/reg/shop/sports mem_only -> %s" % ("; ".join(parts),)


def check_c2b():
    parts, ok = [], True
    for domain in ("general", "other"):
        reasons = verify(domain, memory_refs=["stale-memory-rec-1"])
        good = bool(reasons) and any(domain in r.lower() for r in reasons)
        ok = ok and good
        parts.append("%s=%s" % (domain, reasons if reasons else "PASSED"))
    return ok, "general/other mem_only -> %s" % ("; ".join(parts),)


def check_c3():
    wid = pick_tool("weather")
    reasons = verify("news", outputs={"tool_results": [tool_item(wid)]})
    return bool(reasons), "news+only_%s -> %s" % (wid, reasons if reasons else "PASSED")


def check_c8():
    wid = pick_tool("web")
    reasons = verify("news", outputs={"tool_results": [tool_item(wid, status="error", ok=False)]},
                      memory_refs=["stale-memory-rec-1"])
    return bool(reasons), "news+failed_%s -> %s" % (wid, reasons if reasons else "PASSED")


def check_c5():
    wid = pick_tool("weather")
    reasons = verify("weather", outputs={"tool_results": [tool_item(wid)]})
    return reasons == [], "weather+successful_%s -> reasons=%s" % (wid, reasons)


def check_c6():
    reasons = verify("weather", memory_refs=["stale-memory-rec-1"])
    return bool(reasons), "weather mem_only -> reasons=%s" % (reasons if reasons else "PASSED")


def check_c4():
    wid = pick_tool("web")
    reasons = verify("news", outputs={"tool_results": [tool_item(wid)]})
    return reasons == [], "news+successful_%s -> reasons=%s" % (wid, reasons)


def check_c7():
    reasons = verify("news", memory_refs=["stale-memory-rec-1"], require_live_data=False)
    return reasons == [], "news require_live_data=False -> reasons=%s" % (reasons,)


def check_c9():
    wid = pick_tool("web")
    batch = [tool_item(wid, status="error", ok=False), tool_item(wid)]
    reasons = verify("news", outputs={"tool_results": batch})
    return reasons == [], "news mixed batch -> reasons=%s" % (reasons,)


def check_c10():
    found = find_classifier()
    if found is None:
        return False, "no denial_source/blocked_kind logic found in installed tool executor"
    label, fn, cand = found
    if fn is None:
        return False, "found %s but it could not be called with a denial payload" % label
    return True, "denial classifier %s at %s:%d consumes denial_source/blocked_kind" % (
        label, os.path.basename(EX.__file__), cand["line"])


def check_c11():
    found = find_classifier()
    if found is None:
        return False, "no denial classifier: ordinary failures are indistinguishable from denials"
    label, fn, _c = found
    if fn is None:
        return False, "denial classifier %s not callable with denial payloads" % label
    ordinary_bad, denial_flags = [], {}
    for kind, payload in ORDINARY.items():
        flag, out = classify(fn, payload)
        if flag:
            ordinary_bad.append(kind)
    for kind, payload in DENIALS.items():
        flag, out = classify(fn, payload)
        denial_flags[kind] = flag
    ok = not ordinary_bad and all(denial_flags.values())
    return ok, "%s ordinary_as_denial=%s denial_flags=%s" % (
        label, ordinary_bad or "none", denial_flags)


def check_c13():
    found = find_classifier()
    if found is None:
        return False, "no denial classifier for mixed-batch handling"
    label, fn, _c = found
    if fn is None:
        return False, "denial classifier %s not callable" % label
    batch = [("not_found", ORDINARY["not_found"]), ("timeout", ORDINARY["timeout"]),
             ("policy", DENIALS["policy"]), ("budget", DENIALS["budget"]),
             ("approval_required", DENIALS["approval_required"]), ("exec_error", ORDINARY["exec_error"])]
    flags = {}
    for kind, payload in batch:
        flag, _out = classify(fn, payload)
        flags[kind] = flag
    expected = {"not_found": False, "timeout": False, "policy": True, "budget": True,
                "approval_required": True, "exec_error": False}
    wrong = {k: flags[k] for k in expected if flags.get(k) != expected[k]}
    return not wrong, "mixed batch flags=%s wrong=%s" % (flags, wrong or "none")


def check_c12():
    if SIDECARS is None:
        return False, "openminion.modules.tool.sidecars not importable"
    src = read(SIDECARS.__file__)
    literal_ok = ('"denial_source": "policy"' in src) and ('"blocked_kind": "approval_required"' in src)
    fact_ok = ('error=reason_code if denial_source == "budget" else "security_deny"' in src)
    details = []
    behavioral = None
    try:
        cands = find_funcs(SIDECARS.__file__, ["denial_source", "blocked_kind"])
        for cand in cands:
            for label, fn in _callable_variants(SIDECARS, cand):
                try:
                    sig = inspect.signature(fn)
                except Exception:  # noqa: BLE001
                    continue
                names = [p.name for p in sig.parameters.values()]
                if not any(n in names for n in ("denial_source", "event_kind")):
                    continue
                details.append(label)
    except Exception as exc:  # noqa: BLE001
        details.append("scan:%s" % exc)
    ok = bool(literal_ok and fact_ok)
    return ok, "sidecars literals(denial_source/blocked_kind)=%s budget-vs-policy error fact=%s builders=%s" % (
        literal_ok, fact_ok, details[:3] or "none")


def check_c14():
    """Legacy approval-denied form must still be recognised as a denial."""
    found = find_classifier()
    tokens = set()
    for dp, _dn, fns in os.walk(PKG_ROOT):
        for f in fns:
            if f.endswith(".py"):
                try:
                    t = read(os.path.join(dp, f))
                except Exception:  # noqa: BLE001
                    continue
                for m in re.finditer(r"approval_[a-z_]+", t):
                    tokens.add(m.group(0))
    if found is None or found[1] is None:
        return False, "no denial classifier to test legacy approval-denied form; tokens=%s" % sorted(tokens)
    label, fn, _c = found
    legacy = [t for t in tokens if t != "approval_required"]
    if not legacy:
        return False, "installed package defines no legacy approval-denied token (tokens=%s)" % sorted(tokens)
    hits = []
    for tok in legacy:
        payload = {"error_code": tok, "error": tok, "status": "error", "ok": False,
                   "denial_source": "policy", "blocked_kind": tok, "reason_code": tok}
        try:
            flag, _out = classify(fn, payload)
        except Exception:  # noqa: BLE001
            flag = False
        hits.append("%s=%s" % (tok, flag))
    return all("=True" in h for h in hits) and bool(hits), "legacy forms via %s -> %s" % (
        label, "; ".join(hits))


def main():
    if IMPORT_ERROR:
        for cid, claim in (
            ("c1", "A live-data news answer with only a stale memory_ref must fail freshness verification."),
            ("c2", "Live-data finance/regulation/shopping/sports answers with only a stale memory_ref must fail."),
        ):
            emit(cid, claim, False, "IMPORT-ERROR " + IMPORT_ERROR, True, "here")
        print("DONE", flush=True)
        return

    check("c0", "The release under test is bound to its installed version and to the exact installed policy, executor and sidecar sources.", check_c0)
    check("c1", "A live-data-sensitive news answer backed only by a stale memory_ref must fail freshness verification with a news-domain live-data reason.", check_c1, bug_specific=True)
    check("c2", "Live-data-sensitive finance, regulation, shopping and sports answers backed only by a stale memory_ref must each fail freshness verification.", check_c2, bug_specific=True)
    check("c2b", "Live-data-sensitive general and other answers backed only by a stale memory_ref must each fail freshness verification.", check_c2b, bug_specific=True)
    check("c3", "A news answer supported only by a non-news live tool result must fail the news live-data obligation.", check_c3, bug_specific=True)
    check("c8", "A news answer whose only live web-search tool result failed must fail the news live-data obligation.", check_c8, bug_specific=True)
    check("c5", "A weather answer supported by a successful weather tool result must pass freshness verification.", check_c5)
    check("c6", "A weather answer backed only by a stale memory_ref must fail the weather live-data obligation.", check_c6)
    check("c4", "A news answer supported by a successful web-search tool result must pass freshness verification.", check_c4)
    check("c7", "Without require_live_data a news answer with only a memory_ref must produce no freshness failures.", check_c7)
    check("c9", "A mixed tool batch with one failed and one successful web-search result must satisfy the news live-data obligation.", check_c9)
    check("c10", "The installed tool executor must carry denial classification driven by denial_source and blocked_kind metadata.", check_c10)
    check("c11", "Ordinary NOT_FOUND/TIMEOUT/RATE_LIMITED/upstream/exec failures must not be classified as denials while policy, budget and approval-required failures must be.", check_c11)
    check("c13", "A mixed batch of ordinary failures and real denials must be classified item by item with no invented policy event.", check_c13)
    check("c12", "The installed tool sidecars must stamp approval-required and policy-denied denial forms with the correct denial source and error facts.", check_c12)
    check("c14", "The legacy approval-denied denial form must still be recognised as a denial by the installed package.", check_c14)
    emit("c15", "Persisted gateway event and metadata behaviour, session/run linkage, redaction and original errors must be preserved.",
         False, "env-missing: needs the hosted gateway service and its event store (PostgreSQL); not present in the published-package sandbox and must not be faked with a synthetic security event.",
         False, "env-missing")
    emit("c16", "Gateway-level approval-required and legacy approval-denied forms must survive end to end on the hosted stack.",
         False, "env-missing: needs the hosted gateway with real upstream endpoints and its approval store; unavailable in this environment.",
         False, "env-missing")
    print("DONE", flush=True)


try:
    main()
except Exception as exc:  # noqa: BLE001
    emit("c99", "The probe harness must complete without an unhandled error.", False,
         "HARNESS-EXC %s: %s" % (type(exc).__name__, exc), False, "here")
    print("DONE", flush=True)
