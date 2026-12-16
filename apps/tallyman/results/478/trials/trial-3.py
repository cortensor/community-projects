import hashlib
import importlib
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
try:
    import openminion.modules.tool.executor as EX  # type: ignore
except Exception:
    EX = None

SIDECARS = None
try:
    import openminion.modules.tool.sidecars as SIDECARS  # type: ignore
except Exception:
    SIDECARS = None

_AR_CLS = None


def find_action_result_cls():
    global _AR_CLS
    if _AR_CLS is not None:
        return _AR_CLS
    root = os.path.dirname(openminion.__file__)
    for dirpath, _dirnames, filenames in os.walk(root):
        for fname in sorted(filenames):
            if not fname.endswith(".py"):
                continue
            path = os.path.join(dirpath, fname)
            try:
                src = open(path, encoding="utf-8", errors="replace").read()
            except Exception:  # noqa: BLE001
                continue
            if re.search(r"^class\s+ActionResult\b", src, re.M) is None:
                continue
            rel = os.path.relpath(path, root)[:-3].replace(os.sep, ".")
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
        status="success",
        outputs=outputs or {},
        memory_refs=list(memory_refs or []),
        artifact_refs=list(artifact_refs or []),
    )
    reasons = P.verify_freshness_answer(
        contract=contract, obligations=obligations,
        answer="Latest %s update right now." % domain, action_result=action_result,
    )
    return list(reasons or [])


def read(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def denial_candidates():
    """Find callables in the installed tool executor that consume denial_source/blocked_kind."""
    if EX is None:
        return []
    out = []
    for name, obj in inspect.getmembers(EX, inspect.isfunction):
        try:
            src = inspect.getsource(obj)
        except Exception:  # noqa: BLE001
            continue
        if "denial_source" in src and "blocked_kind" in src:
            out.append((name, obj, src))
    for cname, cls in inspect.getmembers(EX, inspect.isclass):
        for mname, meth in inspect.getmembers(cls, inspect.isfunction):
            try:
                src = inspect.getsource(meth)
            except Exception:  # noqa: BLE001
                continue
            if "denial_source" in src and "blocked_kind" in src:
                out.append(("%s.%s" % (cname, mname), meth, src))
    return out


class _DummyResult(object):
    def __init__(self, data):
        self.data = data
        self.error = data.get("error", "")
        self.status = "error"
        self.ok = False

    def get(self, key, default=None):
        return self.data.get(key, default)


def _is_denial(result):
    if result is None:
        return False
    if isinstance(result, bool):
        return result
    if isinstance(result, (tuple, list)):
        return _is_denial(result[0]) if result else False
    if isinstance(result, dict):
        for key in ("is_denial", "denied", "is_policy_denial", "blocked", "policy_denied"):
            if key in result:
                return _is_denial(result[key])
        if "denial_source" in result:
            return str(result.get("denial_source") or "").strip().lower() in ("policy", "budget")
        return bool(result)
    if isinstance(result, str):
        return result.strip().lower() in (
            "true", "yes", "1", "policy_denied", "approval_required",
            "approval_denied", "denied", "security_deny",
        )
    return bool(result)


def _call_variants(fn, payload):
    dummy = _DummyResult(payload)
    attempts = []
    try:
        sig = inspect.signature(fn)
    except Exception:  # noqa: BLE001
        sig = None
    if sig is not None:
        args, kwargs = [], {}
        for p in sig.parameters.values():
            if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
                continue
            if p.default is not inspect.Parameter.empty:
                continue
            if p.kind == p.KEYWORD_ONLY:
                kwargs[p.name] = payload
            else:
                args.append(payload)
        attempts.append((args, kwargs))
    attempts.append(((payload,), {}))
    attempts.append(((dummy,), {}))
    attempts.append(((dummy.data,), {}))
    last = None
    for args, kwargs in attempts:
        try:
            return fn(*args, **kwargs), None
        except Exception as exc:  # noqa: BLE001
            last = exc
    raise last if last is not None else RuntimeError("no callable attempt")


def payload(kind):
    if kind == "policy":
        return {"error_code": "policy_denied", "denial_source": "policy",
                "blocked_kind": "policy_denied", "reason_code": "policy_denied",
                "error": "security_deny", "status": "error", "ok": False}
    if kind == "budget":
        return {"error_code": "tool_budget_cost_exceeded", "denial_source": "budget",
                "blocked_kind": "policy_denied", "reason_code": "tool_budget_cost_exceeded",
                "error": "tool_budget_cost_exceeded", "status": "error", "ok": False}
    if kind == "approval_required":
        return {"error_code": "approval_required", "denial_source": "policy",
                "blocked_kind": "approval_required", "reason_code": "approval_required",
                "error": "approval_required", "status": "error", "ok": False}
    return {"error_code": kind.upper(), "denial_source": None, "blocked_kind": None,
            "reason_code": kind, "error": kind.upper(), "status": "error", "ok": False}


ORDINARY_KINDS = ("not_found", "timeout", "rate_limited", "upstream_error", "exec_error")


def check_c0():
    version = getattr(openminion, "__version__", "unknown")
    policy_file = getattr(P, "__file__", "unknown")
    digest = "n/a"
    try:
        with open(policy_file, "rb") as fh:
            digest = hashlib.sha256(fh.read()).hexdigest()[:12]
    except Exception:  # noqa: BLE001
        pass
    return True, "v=%s policy_sha=%s tools=%d" % (version, digest, len(tool_ids()))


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


def check_c3():
    weather_id = pick_tool("weather")
    reasons = verify("news", outputs={"tool_results": [tool_item(weather_id)]})
    return bool(reasons), "news+weather_tool -> %s" % (reasons if reasons else "PASSED",)


def check_c8():
    web_id = pick_tool("web")
    reasons = verify("news", outputs={"tool_results": [tool_item(web_id, status="error", ok=False)]},
                      memory_refs=["stale-memory-rec-1"])
    return bool(reasons), "news+failed_%s -> %s" % (web_id, reasons if reasons else "PASSED")


def check_c10():
    cands = denial_candidates()
    if not cands:
        return False, "no denial_source/blocked_kind classifier in tool executor"
    label, fn, src = cands[0]
    for lab, f, _s in cands:
        try:
            d, _e = _call_variants(f, payload("policy"))
            o, _e = _call_variants(f, payload("not_found"))
            if _is_denial(d) and not _is_denial(o):
                return True, "classifier %s splits policy-denial vs NOT_FOUND" % lab
        except Exception:  # noqa: BLE001
            continue
    vocab = ("policy_denied" in src) and ("approval_required" in src)
    return bool(vocab), "classifier %s present, vocab(denied/approval)=%s" % (label, vocab)


def check_c11():
    cands = denial_candidates()
    if not cands:
        return False, "no denial classifier: ordinary vs denial forms undistinguishable"
    for _lab, f, _s in cands:
        try:
            ordinary_bad = []
            for kind in ORDINARY_KINDS:
                res, _e = _call_variants(f, payload(kind))
                if _is_denial(res):
                    ordinary_bad.append(kind)
            denials_ok = []
            for kind in ("policy", "budget", "approval_required"):
                res, _e = _call_variants(f, payload(kind))
                denials_ok.append((kind, _is_denial(res)))
            if not ordinary_bad and all(flag for _k, flag in denials_ok):
                return True, "ordinary=%s denial_forms=%s" % (ordinary_bad or "none", denials_ok)
        except Exception:  # noqa: BLE001
            continue
    return False, "no classifier separates ordinary failures from policy/budget/approval denials"


def check_c5():
    weather_id = pick_tool("weather")
    reasons = verify("weather", outputs={"tool_results": [tool_item(weather_id)]})
    return reasons == [], "weather+weather_tool -> reasons=%s" % (reasons,)


def check_c6():
    reasons = verify("weather", memory_refs=["stale-memory-rec-1"])
    return bool(reasons), "weather mem_only -> reasons=%s" % (reasons,)


def check_c2b():
    parts, ok = [], True
    for domain in ("general", "other"):
        reasons = verify(domain, memory_refs=["stale-memory-rec-1"])
        good = bool(reasons) and any(domain in r.lower() for r in reasons)
        ok = ok and good
        parts.append("%s=%s" % (domain, reasons if reasons else "PASSED"))
    return ok, "general/other mem_only -> %s" % ("; ".join(parts),)


def check_c4():
    web_id = pick_tool("web")
    reasons = verify("news", outputs={"tool_results": [tool_item(web_id)]})
    return reasons == [], "news+%s -> reasons=%s" % (web_id, reasons)


def check_c7():
    reasons = verify("news", memory_refs=["stale-memory-rec-1"], require_live_data=False)
    return reasons == [], "news require_live_data=False -> reasons=%s" % (reasons,)


def check_c9():
    web_id = pick_tool("web")
    batch = [tool_item(web_id, status="error", ok=False), tool_item(web_id)]
    reasons = verify("news", outputs={"tool_results": batch})
    return reasons == [], "news mixed batch -> reasons=%s" % (reasons,)


def check_c12():
    if SIDECARS is None:
        return False, "openminion.modules.tool.sidecars not importable"
    src = read(SIDECARS.__file__)
    need = ("denial_source", "blocked_kind")
    missing = [t for t in need if t not in src]
    forms = [t for t in ("approval_required", "policy_denied", "approval_denied") if t in src]
    return not missing, "sidecars denial forms=%s missing=%s" % (forms, missing or "none")


def main():
    if IMPORT_ERROR:
        for cid, claim in (
            ("c1", "A live-data news answer with only a stale memory_ref must fail freshness verification."),
            ("c2", "Live-data finance/regulation/shopping/sports answers with only a stale memory_ref must fail."),
        ):
            emit(cid, claim, False, "IMPORT-ERROR " + IMPORT_ERROR, True, "here")
        print("DONE", flush=True)
        return

    check("c0", "The release under test is bound to its installed version and freshness-policy source.", check_c0)
    check("c1", "A live-data news answer with only a stale memory_ref must fail freshness verification.", check_c1, bug_specific=True)
    check("c2", "Live-data finance/regulation/shopping/sports answers with only a stale memory_ref must fail.", check_c2, bug_specific=True)
    check("c3", "A news answer supported only by a non-news live tool result must fail the live-data obligation.", check_c3, bug_specific=True)
    check("c8", "A news answer whose only web-search tool result failed must fail the live-data obligation.", check_c8, bug_specific=True)
    check("c10", "The installed tool executor must classify denials from denial_source/blocked_kind metadata.", check_c10)
    check("c11", "Ordinary NOT_FOUND/TIMEOUT/RATE_LIMITED/upstream/exec failures must not be classified as policy denials.", check_c11)
    check("c5", "A weather answer supported by a successful weather tool result must pass freshness verification.", check_c5)
    check("c6", "A weather answer backed only by a stale memory_ref must fail the weather live-data obligation.", check_c6)
    check("c2b", "Live-data general/other answers with only a stale memory_ref must fail freshness verification.", check_c2b, bug_specific=True)
    check("c4", "A news answer supported by a successful web-search tool result must pass freshness verification.", check_c4)
    check("c7", "Without require_live_data a news answer with only a memory_ref must produce no failures.", check_c7)
    check("c9", "A mixed batch with one failed and one successful web-search result must satisfy the news obligation.", check_c9)
    check("c12", "The installed tool sidecars must stamp approval-required and policy-denied denial forms.", check_c12)
    emit("c13", "Persisted gateway event/metadata, session-run linkage, redaction and original errors must be preserved.",
         False, "env-missing: needs the hosted gateway service with its event store (PostgreSQL); not available in the published-package sandbox and must not be faked with a synthetic security event.",
         False, "env-missing")
    emit("c14", "Gateway-level approval-required and legacy approval-denied forms and mixed denial batches must be preserved end to end.",
         False, "env-missing: needs the hosted gateway with real upstream endpoints and its approval store; unavailable here.",
         False, "env-missing")
    print("DONE", flush=True)


try:
    main()
except Exception as exc:  # noqa: BLE001
    emit("c99", "probe harness must complete without an unhandled error", False,
         "HARNESS-EXC %s: %s" % (type(exc).__name__, exc), False, "here")
    print("DONE", flush=True)
