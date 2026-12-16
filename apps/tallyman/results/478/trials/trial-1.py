import hashlib
import importlib
import inspect
import json
import os
import re
from types import SimpleNamespace


def emit(cid, claim, passed, observed, bug_specific=False, scope="here"):
    obs = re.sub(r"\s+", " ", str(observed)).strip()[:300]
    rec = {
        "id": cid,
        "claim": claim,
        "pass": bool(passed),
        "observed": obs,
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }
    print("CHECK " + json.dumps(rec, ensure_ascii=False), flush=True)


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

_AR_CLS = None
_AR_REL = None


def find_action_result_cls():
    """Locate the ActionResult class shipped in the installed openminion package."""
    global _AR_CLS, _AR_REL
    if _AR_CLS is not None:
        return _AR_CLS, _AR_REL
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
                    _AR_CLS, _AR_REL = cls, rel
                    return cls, rel
    return None, None


def make_action_result(**kwargs):
    cls, _rel = find_action_result_cls()
    if cls is None:
        return SimpleNamespace(**kwargs)
    if hasattr(cls, "model_construct"):
        try:
            return cls.model_construct(**kwargs)
        except Exception:  # noqa: BLE001
            pass
    try:
        sig = inspect.signature(cls.__init__)
        allowed = {
            p.name
            for p in sig.parameters.values()
            if p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)
        }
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
    ids = set()
    raw = getattr(P, "ALL_MODEL_TOOL_IDS_SET", None) or set()
    for item in raw:
        ids.add(str(item))
    return sorted(ids)


def pick_tool(kind):
    ids = tool_ids()
    if kind == "web":
        prefer = [i for i in ids if "web" in i.lower() and "search" in i.lower()]
        if prefer:
            return prefer[0]
        prefer = [i for i in ids if "web" in i.lower()]
        if prefer:
            return prefer[0]
        return "web.search"
    prefer = [i for i in ids if "weather" in i.lower()]
    if prefer:
        return prefer[0]
    return "weather"


def tool_item(tool_id, status="success", ok=True):
    return {
        "tool_name": tool_id,
        "name": tool_id,
        "tool": tool_id,
        "tool_id": tool_id,
        "status": status,
        "ok": ok,
        "result": {"items": ["live evidence"], "count": 1},
    }


def verify(domain, *, outputs=None, memory_refs=None, artifact_refs=None,
           require_live_data=True, needs_live_data=True, time_sensitive=True):
    contract = FreshnessContract(
        domain=domain,
        time_sensitive=time_sensitive,
        needs_live_data=needs_live_data,
    )
    obligations = make_obligations(require_live_data)
    action_result = make_action_result(
        status="success",
        outputs=outputs or {},
        memory_refs=list(memory_refs or []),
        artifact_refs=list(artifact_refs or []),
    )
    reasons = P.verify_freshness_answer(
        contract=contract,
        obligations=obligations,
        answer="Latest %s update right now." % domain,
        action_result=action_result,
    )
    return list(reasons or [])


def source_hits(needles, limit=4):
    root = os.path.dirname(openminion.__file__)
    hits = []
    for dirpath, _dirnames, filenames in os.walk(root):
        for fname in sorted(filenames):
            if not fname.endswith(".py"):
                continue
            path = os.path.join(dirpath, fname)
            try:
                text = open(path, encoding="utf-8", errors="replace").read()
            except Exception:  # noqa: BLE001
                continue
            for needle in needles:
                idx = text.find(needle)
                if idx >= 0:
                    line_no = text[:idx].count("\n") + 1
                    hits.append("%s@%d" % (os.path.relpath(path, root), line_no))
                    if len(hits) >= limit:
                        return hits
    return hits


def check_c0():
    version = getattr(openminion, "__version__", "unknown")
    policy_file = getattr(P, "__file__", "unknown")
    digest = "n/a"
    try:
        with open(policy_file, "rb") as fh:
            digest = hashlib.sha256(fh.read()).hexdigest()[:12]
    except Exception:  # noqa: BLE001
        pass
    map_hits = source_hits(["DOMAIN_TOOL", "TOOL_BY_DOMAIN", "LIVE_DATA_TOOL", "DOMAIN_TOOL_IDS"])
    news_map = source_hits(['"news"', "'news'"], limit=6)
    news_web = [h for h in news_map if "news" in h]
    return True, "version=%s policy=%s sha256=%s domain_map_consts=%s news_refs=%s" % (
        version,
        os.path.basename(policy_file),
        digest,
        map_hits or "none",
        (news_web or news_map)[:3] or "none",
    )


def check_c1():
    reasons = verify("news", memory_refs=["stale-memory-rec-1"])
    ok = bool(reasons) and any("news" in r.lower() for r in reasons)
    return ok, "news memory_refs-only reasons=%s" % (reasons,)


def check_c2():
    parts = []
    ok = True
    for domain in ("finance", "regulation", "shopping", "sports"):
        reasons = verify(domain, memory_refs=["stale-memory-rec-1"])
        good = bool(reasons) and any(domain in r.lower() for r in reasons)
        ok = ok and good
        parts.append("%s=%s" % (domain, reasons if reasons else "NO-REASON(passed)"))
    return ok, "; ".join(parts)


def check_c3():
    weather_id = pick_tool("weather")
    reasons = verify("news", outputs={"tool_results": [tool_item(weather_id)]})
    ok = bool(reasons)
    return ok, "news with only %s result reasons=%s" % (weather_id, reasons if reasons else "NO-REASON(passed)")


def check_c8():
    web_id = pick_tool("web")
    reasons = verify(
        "news",
        outputs={"tool_results": [tool_item(web_id, status="error", ok=False)]},
        memory_refs=["stale-memory-rec-1"],
    )
    ok = bool(reasons)
    return ok, "news with failed %s result reasons=%s" % (web_id, reasons if reasons else "NO-REASON(passed)")


def check_c4():
    web_id = pick_tool("web")
    reasons = verify("news", outputs={"tool_results": [tool_item(web_id)]})
    ok = reasons == []
    return ok, "news with successful %s result reasons=%s" % (web_id, reasons)


def check_c5():
    weather_id = pick_tool("weather")
    reasons = verify("weather", outputs={"tool_results": [tool_item(weather_id)]})
    ok = reasons == []
    return ok, "weather with successful %s result reasons=%s" % (weather_id, reasons)


def check_c6():
    reasons = verify("weather", memory_refs=["stale-memory-rec-1"])
    ok = bool(reasons)
    return ok, "weather memory_refs-only reasons=%s" % (reasons if reasons else "NO-REASON(passed)")


def check_c7():
    reasons = verify("news", memory_refs=["stale-memory-rec-1"], require_live_data=False)
    ok = reasons == []
    return ok, "news require_live_data=False reasons=%s" % (reasons,)


def check_c9():
    web_id = pick_tool("web")
    batch = [tool_item(web_id, status="error", ok=False), tool_item(web_id)]
    reasons = verify("news", outputs={"tool_results": batch})
    ok = reasons == []
    return ok, "news mixed batch (failed+successful %s) reasons=%s" % (web_id, reasons)


def check_c10():
    hits = []
    for needle in ("denial_source", "blocked_kind", "policy_denied", "error_code"):
        found = source_hits([needle], limit=2)
        hits.append("%s=%s" % (needle, ",".join(found) if found else "absent"))
    ok = all("absent" not in part for part in hits)
    return ok, "; ".join(hits)


def main():
    if IMPORT_ERROR:
        for cid, claim in (
            ("c1", "news-domain live-data obligation must reject a memory_refs-only answer"),
            ("c2", "finance/regulation/shopping/sports live-data obligations must reject a memory_refs-only answer"),
        ):
            emit(cid, claim, False, "IMPORT-ERROR " + IMPORT_ERROR, True, "here")
        print("DONE", flush=True)
        return

    check(
        "c0",
        "The published openminion release under test is identified by installed version and freshness-policy source binding.",
        check_c0,
    )
    check(
        "c1",
        "A live-data-sensitive news answer backed only by a stale memory_ref must fail freshness verification with a news-domain live-data reason.",
        check_c1,
        bug_specific=True,
    )
    check(
        "c2",
        "Live-data-sensitive finance, regulation, shopping and sports answers backed only by a stale memory_ref must each fail freshness verification.",
        check_c2,
        bug_specific=True,
    )
    check(
        "c3",
        "A news answer supported only by a non-news live tool result must still fail the news live-data obligation.",
        check_c3,
        bug_specific=True,
    )
    check(
        "c8",
        "A news answer whose only live web-search tool result failed must not satisfy the news live-data obligation.",
        check_c8,
        bug_specific=True,
    )
    check(
        "c4",
        "A news answer supported by a successful canonical web-search tool result must pass freshness verification.",
        check_c4,
    )
    check(
        "c5",
        "A weather answer supported by a successful canonical weather tool result must pass freshness verification.",
        check_c5,
    )
    check(
        "c6",
        "A weather answer backed only by a stale memory_ref must fail the weather live-data obligation.",
        check_c6,
    )
    check(
        "c7",
        "When the live-data obligation is not required, a news answer with only a memory_ref must not produce freshness failures.",
        check_c7,
    )
    check(
        "c9",
        "A mixed tool batch containing one failed and one successful web-search result must satisfy the news live-data obligation.",
        check_c9,
    )
    check(
        "c10",
        "The installed package carries the denial-classification metadata contract (error_code, denial_source, blocked_kind, policy_denied).",
        check_c10,
    )
    emit(
        "c11",
        "Gateway denial classification must distinguish ordinary NOT_FOUND/TIMEOUT/RATE_LIMITED/upstream/exec failures from real policy/budget denials.",
        False,
        "env-missing: needs the hosted gateway stack with PostgreSQL and real upstream endpoints; the published sandbox exposes only the verification module and no gateway service.",
        False,
        "env-missing",
    )
    emit(
        "c12",
        "Gateway approval-required / legacy approval-denied forms, persisted gateway event metadata, session-run linkage, redaction and original errors must be preserved.",
        False,
        "env-missing: needs the hosted gateway service and its approval store; unavailable in the published-package sandbox and must not be faked with a synthetic security event.",
        False,
        "env-missing",
    )
    print("DONE", flush=True)


try:
    main()
except Exception as exc:  # noqa: BLE001
    emit("c99", "probe harness must complete without an unhandled error", False,
         "HARNESS-EXC %s: %s" % (type(exc).__name__, exc), False, "here")
    print("DONE", flush=True)
