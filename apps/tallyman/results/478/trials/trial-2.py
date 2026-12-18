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
    import openminion.modules.tool.executor as EX
except Exception as exc:  # noqa: BLE001
    IMPORT_ERROR = "%s: %s" % (type(exc).__name__, exc)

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


def pkg_files_with(token):
    root = os.path.dirname(openminion.__file__)
    out = []
    for dp, _dn, fns in os.walk(root):
        for f in sorted(fns):
            if f.endswith(".py"):
                p = os.path.join(dp, f)
                try:
                    if token in read(p):
                        out.append(os.path.relpath(p, root))
                except Exception:  # noqa: BLE001
                    continue
    return out


def funcs_with(path, tokens, window=70):
    lines = read(path).splitlines()
    out = []
    for i, line in enumerate(lines):
        m = re.match(r"^def\s+(\w+)\s*\(", line)
        if m:
            body = "\n".join(lines[i:i + window])
            if all(t in body for t in tokens):
                out.append(m.group(1) + line.strip()[3:60])
    return out


def check_c0():
    version = getattr(openminion, "__version__", "unknown")
    policy_file = getattr(P, "__file__", "unknown")
    digest = "n/a"
    try:
        with open(policy_file, "rb") as fh:
            digest = hashlib.sha256(fh.read()).hexdigest()[:12]
    except Exception:  # noqa: BLE001
        pass
    ids = tool_ids()
    rel = [i for i in ids if any(k in i.lower() for k in ("web", "weather", "search"))]
    return True, "version=%s policy_sha=%s tool_ids=%d relevant=%s" % (
        version, digest, len(ids), rel[:6])


def check_c1():
    reasons = verify("news", memory_refs=["stale-memory-rec-1"])
    return bool(reasons) and any("news" in r.lower() for r in reasons), \
        "news memory_only reasons=%s" % (reasons,)


def check_c2():
    parts, ok = [], True
    for domain in ("finance", "regulation", "shopping", "sports", "general", "other"):
        reasons = verify(domain, memory_refs=["stale-memory-rec-1"])
        good = bool(reasons) and any(domain in r.lower() for r in reasons)
        ok = ok and good
        parts.append("%s=%s" % (domain, reasons if reasons else "PASSED(no reason)"))
    return ok, "; ".join(parts)


def check_c3():
    weather_id = pick_tool("weather")
    reasons = verify("news", outputs={"tool_results": [tool_item(weather_id)]})
    return bool(reasons), "news with only %s reasons=%s" % (weather_id, reasons if reasons else "PASSED(no reason)")


def check_c8():
    web_id = pick_tool("web")
    reasons = verify("news", outputs={"tool_results": [tool_item(web_id, status="error", ok=False)]},
                      memory_refs=["stale-memory-rec-1"])
    return bool(reasons), "news with failed %s reasons=%s" % (web_id, reasons if reasons else "PASSED(no reason)")


def check_c4():
    web_id = pick_tool("web")
    reasons = verify("news", outputs={"tool_results": [tool_item(web_id)]})
    return reasons == [], "news with successful %s reasons=%s" % (web_id, reasons)


def check_c5():
    weather_id = pick_tool("weather")
    reasons = verify("weather", outputs={"tool_results": [tool_item(weather_id)]})
    return reasons == [], "weather with successful %s reasons=%s" % (weather_id, reasons)


def check_c6():
    reasons = verify("weather", memory_refs=["stale-memory-rec-1"])
    return bool(reasons), "weather memory_only reasons=%s" % (reasons if reasons else "PASSED(no reason)")


def check_c7():
    reasons = verify("news", memory_refs=["stale-memory-rec-1"], require_live_data=False)
    return reasons == [], "news require_live_data=False reasons=%s" % (reasons,)


def check_c9():
    web_id = pick_tool("web")
    batch = [tool_item(web_id, status="error", ok=False), tool_item(web_id)]
    reasons = verify("news", outputs={"tool_results": batch})
    return reasons == [], "news mixed batch reasons=%s" % (reasons,)


def check_c10():
    """Discovery: where does the installed package consume denial_source/blocked_kind?"""
    ds = pkg_files_with("denial_source")
    bk = pkg_files_with("blocked_kind")
    ex_src = read(EX.__file__)
    return True, "denial_source_files=%s blocked_kind_files=%s executor_has_both=%s" % (
        ds[:5], bk[:5], ("denial_source" in ex_src and "blocked_kind" in ex_src))


def check_c11():
    """Discovery: candidate classifier functions inside modules/tool/executor.py."""
    cands = funcs_with(EX.__file__, ["denial_source", "blocked_kind"])
    if not cands:
        cands = funcs_with(EX.__file__, ["denial_source"])
    return True, "executor_candidates=%s" % (cands[:4],)


def check_c12():
    """Discovery: candidate functions in the whole package that consume both tokens."""
    root = os.path.dirname(openminion.__file__)
    out = []
    for dp, _dn, fns in os.walk(root):
        for f in sorted(fns):
            if not f.endswith(".py"):
                continue
            p = os.path.join(dp, f)
            try:
                c = funcs_with(p, ["denial_source", "blocked_kind"])
            except Exception:  # noqa: BLE001
                continue
            for name in c[:1]:
                out.append("%s:%s" % (os.path.relpath(p, root).replace(os.sep, "/"), name))
    return True, "pkg_candidates=%s" % (out[:6],)


def check_c13():
    """Discovery: names of executor module-level callables that look like denial classifiers."""
    names = []
    for name, obj in inspect.getmembers(EX, inspect.isfunction):
        if any(k in name.lower() for k in ("deni", "block", "policy", "secur", "approval")):
            try:
                names.append("%s%s" % (name, str(inspect.signature(obj))[:40]))
            except Exception:  # noqa: BLE001
                names.append(name)
    return True, "executor_callables=%s" % (names[:6],)


def check_c14():
    """Discovery: brain-side consumers of denial metadata (post-execution security metadata)."""
    root = os.path.dirname(openminion.__file__)
    out = []
    for dp, _dn, fns in os.walk(root):
        for f in sorted(fns):
            if f.endswith(".py") and ("brain" in dp):
                p = os.path.join(dp, f)
                try:
                    c = funcs_with(p, ["denial_source"], window=120)
                except Exception:  # noqa: BLE001
                    continue
                for name in c[:2]:
                    out.append("%s:%s" % (os.path.relpath(p, root).replace(os.sep, "/"), name))
    return True, "brain_consumers=%s" % (out[:6],)


def main():
    if IMPORT_ERROR:
        for cid, claim in (
            ("c1", "news live-data obligation must reject a memory_refs-only answer"),
            ("c2", "finance/regulation/shopping/sports live-data obligations must reject a memory_refs-only answer"),
        ):
            emit(cid, claim, False, "IMPORT-ERROR " + IMPORT_ERROR, True, "here")
        print("DONE", flush=True)
        return

    check("c0", "The release under test is bound to its installed version and freshness-policy source.", check_c0)
    check("c1", "A live-data-sensitive news answer backed only by a stale memory_ref must fail freshness verification with a news-domain live-data reason.", check_c1, bug_specific=True)
    check("c2", "Live-data-sensitive finance, regulation, shopping, sports, general and other answers backed only by a stale memory_ref must each fail freshness verification.", check_c2, bug_specific=True)
    check("c3", "A news answer supported only by a non-news live tool result must still fail the news live-data obligation.", check_c3, bug_specific=True)
    check("c8", "A news answer whose only live web-search tool result failed must not satisfy the news live-data obligation.", check_c8, bug_specific=True)
    check("c4", "A news answer supported by a successful canonical web-search tool result must pass freshness verification.", check_c4)
    check("c5", "A weather answer supported by a successful canonical weather tool result must pass freshness verification.", check_c5)
    check("c6", "A weather answer backed only by a stale memory_ref must fail the weather live-data obligation.", check_c6)
    check("c7", "When the live-data obligation is not required, a news answer with only a memory_ref must not produce freshness failures.", check_c7)
    check("c9", "A mixed tool batch containing one failed and one successful web-search result must satisfy the news live-data obligation.", check_c9)
    check("c10", "Discovery: the installed package must expose denial_source/blocked_kind metadata handling.", check_c10)
    check("c11", "Discovery: the tool executor must expose a denial classifier over denial_source/blocked_kind.", check_c11)
    check("c12", "Discovery: a denial classifier exists somewhere in the installed package.", check_c12)
    check("c13", "Discovery: the tool executor exposes denial/policy/approval callables.", check_c13)
    check("c14", "Discovery: brain runtime consumes denial metadata for post-execution security metadata.", check_c14)
    print("DONE", flush=True)


try:
    main()
except Exception as exc:  # noqa: BLE001
    emit("c99", "probe harness must complete without an unhandled error", False,
         "HARNESS-EXC %s: %s" % (type(exc).__name__, exc), False, "here")
    print("DONE", flush=True)
