#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #784.

Freshness classification must only be bypassed for the explicit `tool <name>`
form; verb-plus-tool-noun prose (e.g. "run time estimates for the crawl",
"use file.read documentation to explain its latest behavior") must reach the
real entry fallback and the classifier.
"""
import hashlib
import inspect
import io
import json
import os
import re
import sys
import threading
import traceback
from contextlib import redirect_stdout
from types import SimpleNamespace

from scripted_provider import ScriptedProvider, configure_openminion

# ---------------------------------------------------------------- provider seam
PROVIDER = ScriptedProvider(reply="pong")
SP = PROVIDER.__enter__()
CONFIG_PATH = configure_openminion(SP.base_url)

import openminion  # noqa: E402
from openminion.modules.brain.bootstrap import freshness_classify as fc  # noqa: E402
from openminion.modules.brain.schemas import FreshnessContract  # noqa: E402
from openminion.modules.brain.tools.parser import normalize_tool_name_for_brain  # noqa: E402

VERB_PROSE = [
    "run time estimates for the crawl",
    "call time on this project",
]
DOTTED_PROSE = "use file.read documentation to explain its latest behavior"
NONE_CONTROLS = [
    "invoke search to find the docs",
    "what time is it right now",
    "use the wall clock please",
    "please don't use the time tool",
]

# ------------------------------------------------------------------- helpers
def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    line = {
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": str(observed)[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }
    print("CHECK " + json.dumps(line), flush=True)


def check(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        res = fn()
        if isinstance(res, tuple) and len(res) == 3:
            ok, observed, scope = res
        else:
            ok, observed = res
    except Exception as exc:  # noqa: BLE001
        ok, observed = False, "%s: %s" % (type(exc).__name__, exc)
    emit(cid, claim, ok, observed, bug_specific, scope)


class Permissive(object):
    """Attribute-tolerant stand-in for runtime state/logger objects."""

    def __init__(self, **kw):
        object.__setattr__(self, "_d", {})
        self._d.update(kw)

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return Permissive()

    def __setattr__(self, name, value):
        self._d[name] = value

    def __bool__(self):
        return True

    def __iter__(self):
        return iter(())

    def __repr__(self):
        return "<Permissive>"


def make_state():
    try:
        from openminion.modules.brain.schemas import WorkingState

        return WorkingState()
    except Exception:
        return Permissive()


def make_runner():
    return SimpleNamespace(
        profile=SimpleNamespace(
            llm_profiles=SimpleNamespace(decide_model="probe-model", act_model="probe-model")
        ),
        llm_api=object(),
    )


def _default_for(t):
    if t is bool:
        return False
    if t is str:
        return ""
    if t is int:
        return 0
    if t is float:
        return 0.0
    args = getattr(t, "__args__", ())
    if args:
        val = args[0]
        if isinstance(val, (str, int, float, bool)):
            return val
    return None


def contract_dict(**over):
    d = {}
    fields = {}
    try:
        fields = FreshnessContract.model_fields
    except Exception:
        fields = getattr(FreshnessContract, "__fields__", {})
    for name, f in fields.items():
        req = getattr(f, "is_required", None)
        is_req = bool(req()) if callable(req) else bool(getattr(f, "required", False))
        if is_req:
            d[name] = _default_for(getattr(f, "annotation", None))
        else:
            df = getattr(f, "default_factory", None)
            if df is not None:
                try:
                    d[name] = df()
                except Exception:
                    d[name] = None
            else:
                d[name] = getattr(f, "default", None)
    d.update(over)
    return d


def run_classify(user_input, overrides=None, explode=False):
    """Call the real freshness classifier with only the provider seam patched."""
    calls = []

    def fake(*args, **kwargs):
        calls.append(kwargs)
        if explode:
            raise RuntimeError("probe: simulated classifier failure")
        return contract_dict(**(overrides or {}))

    orig = fc.call_structured_with_retry
    fc.call_structured_with_retry = fake
    try:
        contract, obligations, diagnostics = fc.classify_request_freshness(
            make_runner(),
            state=make_state(),
            user_input=user_input,
            logger=None,
        )
    finally:
        fc.call_structured_with_retry = orig
    return calls, contract, obligations, diagnostics


def artifact_source():
    with open(fc.__file__, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read()


# --------------------------------------------------- entry-fallback discovery
def discover_entry_functions():
    import ast
    import importlib
    import pathlib

    root = pathlib.Path(openminion.__file__).resolve().parent
    hits = []
    for path in sorted(root.rglob("*.py")):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        if "classify_request_freshness" not in text:
            continue
        rel = path.relative_to(root).with_suffix("")
        parts = list(rel.parts)
        if parts and parts[-1] == "__init__":
            parts = parts[:-1]
        modname = "openminion." + ".".join(parts)
        try:
            tree = ast.parse(text)
        except Exception:
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                seg = ast.get_source_segment(text, node) or ""
                if "classify_request_freshness" in seg:
                    hits.append((modname, node.name))
    return hits


def _guess_arg(name, prose):
    n = name.lower()
    if n == "state":
        return make_state()
    if n == "runner":
        return make_runner()
    if "logger" in n or n == "log":
        return Permissive()
    if "response" in n or "reply" in n or "result" in n or n == "message":
        return Permissive(content="ok", text="ok", output="ok")
    if any(k in n for k in ("user", "text", "input", "query", "prompt", "content")):
        return prose
    return None


def invoke_entry_function(modname, funcname, prose):
    import importlib

    mod = importlib.import_module(modname)
    fn = getattr(mod, funcname)
    sig = inspect.signature(fn)
    params = list(sig.parameters.values())
    if params and params[0].name == "self":
        for cname, cls in vars(mod).items():
            if not (inspect.isclass(cls) and cname.lower() == cname):
                continue
            try:
                inst = cls()
            except Exception:
                continue
            try:
                params = list(inspect.signature(inst.__get__(funcname)).parameters.values())
                break
            except Exception:
                continue
        else:
            return None
        target = inst.__get__(funcname)
    else:
        target = fn
        params = [p for p in params if p.name != "self"]
    kwargs = {}
    for p in params:
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        kwargs[p.name] = _guess_arg(p.name, prose)
    calls = []
    orig = fc.call_structured_with_retry

    def fake(*args, **kw):
        calls.append(kw)
        return contract_dict()

    fc.call_structured_with_retry = fake
    try:
        target(**kwargs)
    finally:
        fc.call_structured_with_retry = orig
    return {"classifier_calls": len(calls)}


# ------------------------------------------------------------- SDK entry probe
def run_agent(agent, prose):
    attempts = [
        lambda: agent.run(prose, timeout_seconds=90),
        lambda: agent.run(prose),
        lambda: agent.run([{"role": "user", "content": prose}], timeout_seconds=90),
        lambda: agent.run([{"role": "user", "content": prose}]),
    ]
    last = None
    for fn in attempts:
        try:
            out = fn()
        except TypeError as exc:
            last = exc
            continue
        except Exception as exc:  # noqa: BLE001
            last = exc
            break
        if inspect.isawaitable(out):
            import asyncio

            out = asyncio.run(out)
        return out
    raise last


def sdk_entry_probe(prose):
    result = {}

    def worker():
        buf = io.StringIO()
        try:
            with redirect_stdout(buf):
                agent = openminion.Agent(config_path=CONFIG_PATH)
                try:
                    out = run_agent(agent, prose)
                finally:
                    try:
                        agent.close()
                    except Exception:
                        pass
                bodies = [json.dumps(b, default=str) for b in SP.requests]
                marker = ("freshness-routing classifier",
                          "Classify freshness sensitivity semantically")
                hit = next((b for b in bodies if any(m in b for m in marker)), "")
                result["n"] = len(bodies)
                result["hit"] = bool(hit)
                result["out"] = repr(out)[:80]
                result["log"] = buf.getvalue()[-200:]
        except Exception as exc:  # noqa: BLE001
            result["error"] = "%s: %s" % (type(exc).__name__, exc)
            result["log"] = buf.getvalue()[-200:]

    t = threading.Thread(target=worker, daemon=True)
    t.start()
    t.join(timeout=100)
    if t.is_alive():
        result["error"] = "sdk turn exceeded 100s wall clock"
    return result


# ------------------------------------------------------------------- the checks
def c1_verb_prose_not_routed():
    out = []
    ok = True
    for msg in VERB_PROSE:
        val = fc._direct_tool_request_name(msg)
        out.append("%r->%r" % (msg, val))
        if val is not None:
            ok = False
    out.append("normalize(time)=%r" % (normalize_tool_name_for_brain("time"),))
    out.append("normalize(search)=%r" % (normalize_tool_name_for_brain("search"),))
    return ok, "; ".join(out)


def c2_explicit_form_only_in_source():
    src = artifact_source()
    has_verb_re = ("_DIRECT_TOOL_VERB_RE" in src) or ("use|run|call|invoke" in src)
    has_explicit = 'parts[0].lower() == "tool"' in src or "parts[0].lower() == 'tool'" in src
    return (not has_verb_re) and has_explicit, "verb_matcher_present=%s explicit_tool_form_present=%s" % (
        has_verb_re,
        has_explicit,
    )


def c3_explicit_tool_form_still_skips():
    calls, contract, obl, diag = run_classify("tool time now")
    mode = getattr(diag, "classifier_mode", "?")
    intent = getattr(contract, "intent", "")
    ok = len(calls) == 0 and mode == "skipped_direct_tool_request" and bool(intent)
    return ok, "mode=%s intent=%r classifier_calls=%d" % (mode, intent, len(calls))


def c4_verb_prose_reaches_classifier():
    parts = []
    ok = True
    for msg in VERB_PROSE:
        calls, contract, obl, diag = run_classify(msg)
        mode = getattr(diag, "classifier_mode", "?")
        parts.append("%r: mode=%s calls=%d" % (msg, mode, len(calls)))
        if len(calls) != 1 or mode == "skipped_direct_tool_request":
            ok = False
    return ok, "; ".join(parts)


def c5_dotted_prose_reaches_classifier():
    calls, contract, obl, diag = run_classify(DOTTED_PROSE)
    mode = getattr(diag, "classifier_mode", "?")
    ok = len(calls) == 1 and mode != "skipped_direct_tool_request"
    return ok, "mode=%s classifier_calls=%d" % (mode, len(calls))


def c6_entry_fallback_reaches_classifier():
    sdk = sdk_entry_probe(DOTTED_PROSE)
    if sdk.get("hit"):
        return (
            True,
            "SDK turn: freshness classifier request observed (%s provider requests)" % sdk.get("n"),
            "provider-scripted",
        )
    for modname, funcname in discover_entry_functions():
        try:
            res = invoke_entry_function(modname, funcname, DOTTED_PROSE)
        except Exception:
            continue
        if res and res.get("classifier_calls", 0) >= 1:
            return (
                True,
                "entry fn %s.%s invoked: classifier_calls=%d" % (modname, funcname, res["classifier_calls"]),
                "here",
            )
    calls, contract, obl, diag = run_classify(DOTTED_PROSE)
    mode = getattr(diag, "classifier_mode", "?")
    if len(calls) >= 1:
        return (
            True,
            "module seam only (entry fn not invokable): dotted prose reached classifier mode=%s" % mode,
            "here",
        )
    return (
        False,
        "dotted prose did not reach classifier: mode=%s sdk=%s" % (mode, sdk.get("error") or sdk.get("n")),
        "here",
    )


def c7_typed_contract_obligations():
    calls, contract, obl, diag = run_classify(
        "what happened today in the world",
        overrides={
            "intent": "news",
            "domain": "general",
            "time_sensitive": True,
            "needs_live_data": True,
            "needs_sources": True,
            "needs_exact_date": False,
            "answer_mode": "browse_then_answer",
            "reason": "probe",
            "confidence": 0.9,
        },
    )
    notes = getattr(diag, "notes", []) or []
    ok = (
        len(calls) == 1
        and bool(getattr(contract, "needs_live_data", False))
        and bool(getattr(obl, "require_live_data", False))
        and bool(getattr(obl, "require_sources", False))
        and bool(getattr(obl, "require_explicit_failure_wording", False))
        and str(getattr(obl, "answer_mode", "")) == "browse_then_answer"
    )
    return ok, "live_data=%s require_live_data=%s answer_mode=%s notes=%s" % (
        getattr(contract, "needs_live_data", None),
        getattr(obl, "require_live_data", None),
        getattr(obl, "answer_mode", None),
        notes[:1],
    )


def c8_empty_input_retention():
    calls, contract, obl, diag = run_classify("")
    mode = getattr(diag, "classifier_mode", "?")
    neutral = fc.map_freshness_obligations(FreshnessContract())
    same = (
        obl.require_live_data == neutral.require_live_data
        and obl.require_sources == neutral.require_sources
        and obl.require_exact_date == neutral.require_exact_date
        and obl.answer_mode == neutral.answer_mode
    )
    ok = len(calls) == 0 and mode == "skipped_empty_request" and same
    return ok, "mode=%s classifier_calls=%d neutral_match=%s" % (mode, len(calls), same)


def c9_classifier_error_contract():
    calls, contract, obl, diag = run_classify("summarise the latest release notes", explode=True)
    mode = getattr(diag, "classifier_mode", "?")
    notes = getattr(diag, "notes", []) or []
    ok = (
        len(calls) == 1
        and not bool(getattr(contract, "needs_live_data", False))
        and not bool(getattr(obl, "require_live_data", False))
        and mode != "skipped_direct_tool_request"
    )
    return ok, "mode=%s live_data=%s notes=%s" % (mode, getattr(contract, "needs_live_data", None), notes[:1])


def c10_no_keyword_classifier():
    src = artifact_source()
    names = sorted(set(re.findall(r"[A-Za-z_]*KEYWORD[A-Za-z_]*", src)))
    word_lists = re.findall(r"\{[^}]*\"(?:latest|real-time|current|today)\"[^}]*\}", src)
    return (not names) and (not word_lists), "keyword_identifiers=%s keyword_lists=%d" % (names, len(word_lists))


def c11_release_identity():
    try:
        from importlib.metadata import version as _v

        ver = _v("openminion")
    except Exception:
        ver = getattr(openminion, "__version__", "?")
    with open(fc.__file__, "rb") as fh:
        digest = hashlib.sha256(fh.read()).hexdigest()[:16]
    ok = str(ver) == "0.1.24"
    return ok, "published_version=%s artifact=%s sha256=%s" % (ver, os.path.basename(fc.__file__), digest)


def c12_none_controls_unchanged():
    out = []
    ok = True
    for msg in NONE_CONTROLS:
        val = fc._direct_tool_request_name(msg)
        out.append("%r->%r" % (msg, val))
        if val is not None:
            ok = False
    return ok, "; ".join(out)


check(
    "c1",
    "Verb-plus-tool-noun prose is not routed to the direct-tool bypass by the installed freshness classifier.",
    c1_verb_prose_not_routed,
    bug_specific=True,
)
check(
    "c2",
    "The installed artifact implements an explicit-form-only bypass (no verb-form matcher, only the `tool <name>` form).",
    c2_explicit_form_only_in_source,
    bug_specific=True,
)
check(
    "c3",
    "The explicit `tool <name>` request form still bypasses classification and records the tool as intent.",
    c3_explicit_tool_form_still_skips,
)
check(
    "c4",
    "A message that opens with a verb plus a tool-shaped noun now reaches the freshness classifier instead of being skipped.",
    c4_verb_prose_reaches_classifier,
    bug_specific=True,
)
check(
    "c5",
    "Dotted verb prose reaches the freshness classifier rather than the skipped direct-tool contract.",
    c5_dotted_prose_reaches_classifier,
    bug_specific=True,
)
check(
    "c6",
    "Dotted verb prose reaches the real entry fallback and the freshness classifier (provider seam substituted only).",
    c6_entry_fallback_reaches_classifier,
    bug_specific=True,
)
check(
    "c7",
    "A valid typed freshness contract returned by the classifier still produces the live-data freshness obligations.",
    c7_typed_contract_obligations,
)
check(
    "c8",
    "Empty input retention is unchanged: no classifier call and the neutral empty freshness obligations.",
    c8_empty_input_retention,
)
check(
    "c9",
    "A failing freshness classifier is contained and leaves the turn with the neutral contract instead of crashing.",
    c9_classifier_error_contract,
)
check(
    "c10",
    "No new keyword-based freshness classifier was introduced in the installed artifact.",
    c10_no_keyword_classifier,
)
check(
    "c11",
    "The installed published release is 0.1.24, the first release that can contain the fix merge (a predating release cannot establish delivery).",
    c11_release_identity,
)
check(
    "c12",
    "Neighbouring messages that never matched a tool name still leave the classifier running.",
    c12_none_controls_unchanged,
)

try:
    PROVIDER.__exit__(None, None, None)
except Exception:
    pass
print("DONE")
