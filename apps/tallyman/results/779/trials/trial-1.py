#!/usr/bin/env python3
"""Release-acceptance probe for issue #779 (openminion), fixed by PR #781 (docs slice).

Acceptance items from the maintainer note:
  A1 published release/source revision containing merge #781 + canonical configuration-compatibility page/index link
  A2 published page preserves: top-level field names, parser 0-to-1 qualification, in-tree-only consumer
     statement, historical selector distinction, effective context-owner limit, working relative links
  A3 published source still matches the documented owners (documentation slice, NOT an enforcement fix)
"""
import dataclasses
import importlib
import importlib.metadata as md
import json
import pathlib
import pkgutil
import sys

import openminion

PKG = pathlib.Path(openminion.__file__).parent
MERGE_REV = "84b2b27e5915cee3e9a91d53c1fa024b3d6f47aa"
CONTRIB_REV = "f1121d3590a252dadeeb4dee0106473dcb1dd843"


def emit(cid, claim, ok, observed, bug_specific, scope):
    print("CHECK " + json.dumps({
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": str(observed)[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }, ensure_ascii=False), flush=True)


def run(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        ok, obs = fn()
    except Exception as exc:
        ok, obs = False, "%s: %s" % (type(exc).__name__, exc)
    emit(cid, claim, ok, obs, bug_specific, scope)


def rel(p):
    return str(pathlib.Path(p).relative_to(PKG)).replace("\\", "/")


def py_sources():
    for p in PKG.rglob("*.py"):
        try:
            yield p, p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue


# --------------------------------------------------------------- config API discovery
DANGEROUS = ("delete", "remove", "purge", "drop", "reset", "start", "run", "connect",
             "migrate", "serve", "spawn", "close", "stop", "install", "download", "init_")
_CANDS = None


def _config_modules():
    mods = []
    try:
        import openminion.base.config as cfgpkg
        mods.append(cfgpkg)
        for m in pkgutil.walk_packages(cfgpkg.__path__, cfgpkg.__name__ + "."):
            try:
                mods.append(importlib.import_module(m.name))
            except Exception:
                continue
    except Exception:
        pass
    return mods


CONFIG_MODULES = _config_modules()


def candidates():
    global _CANDS
    if _CANDS is not None:
        return _CANDS
    out, seen = [], set()
    for m in CONFIG_MODULES:
        for name in sorted(dir(m)):
            if name.startswith("_"):
                continue
            try:
                obj = getattr(m, name)
            except Exception:
                continue
            if obj is None or not callable(obj):
                continue
            mod_of = getattr(obj, "__module__", "") or ""
            if not mod_of.startswith("openminion."):
                continue
            low = name.lower()
            if any(d in low for d in DANGEROUS):
                continue
            key = (m.__name__, name)
            if key in seen:
                continue
            seen.add(key)
            out.append((m.__name__ + "." + name, obj))
    _CANDS = out
    return out


def extract_si(obj, depth=0, seen=None):
    """Find a self-improvement config object (with max_applied_notes) inside a parse result."""
    if seen is None:
        seen = set()
    if obj is None or depth > 5 or id(obj) in seen:
        return None
    seen.add(id(obj))
    if isinstance(obj, (str, bytes, int, float, bool)):
        return None
    si = getattr(obj, "self_improvement", None)
    if si is not None and hasattr(si, "max_applied_notes"):
        return si
    if isinstance(obj, dict):
        for key in ("self_improvement", "runtime", "config", "settings"):
            if key in obj:
                got = extract_si(obj[key], depth + 1, seen)
                if got is not None:
                    return got
        for v in list(obj.values()):
            got = extract_si(v, depth + 1, seen)
            if got is not None:
                return got
        return None
    if isinstance(obj, (list, tuple, set)):
        for v in obj:
            got = extract_si(v, depth + 1, seen)
            if got is not None:
                return got
        return None
    for attr in ("config", "runtime", "settings", "value"):
        got = extract_si(getattr(obj, attr, None), depth + 1, seen)
        if got is not None:
            return got
    return None


def find_dict_key(obj, key, depth=0, seen=None):
    if seen is None:
        seen = set()
    if obj is None or depth > 5 or id(obj) in seen:
        return None
    seen.add(id(obj))
    if isinstance(obj, dict):
        if key in obj:
            return obj
        for v in list(obj.values()):
            got = find_dict_key(v, key, depth + 1, seen)
            if got is not None:
                return got
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            got = find_dict_key(v, key, depth + 1, seen)
            if got is not None:
                return got
    return None


def parse_si(payload):
    """Call the published config parser and return (fn name, self-improvement cfg, full result)."""
    cands = candidates()

    def score(item):
        n = item[0].lower()
        return 0 if any(h in n for h in ("parse", "load", "from_", "build")) else 1

    for name, fn in sorted(cands, key=score):
        for args, kwargs in (((payload,), {}), ((), {"payload": payload}),
                             ((), {"config": payload}), ((), {"data": payload})):
            try:
                res = fn(*args, **kwargs)
            except Exception:
                continue
            si = extract_si(res)
            if si is not None:
                return name, si, res
    return None, None, None


def serialize_payload(cfg, payload):
    """Call the published config serializer and return (fn name, dict carrying the keys)."""
    cands = candidates()

    def score(item):
        n = item[0].lower()
        return 0 if any(h in n for h in ("serial", "dump", "payload", "to_dict", "render",
                                        "write", "save", "export")) else 1

    for name, fn in sorted(cands, key=score):
        for arg in (cfg, payload):
            try:
                res = fn(arg)
            except Exception:
                continue
            d = find_dict_key(res, "max_applied_notes")
            if d is not None:
                return name, d
    return None, None


def si_payload(values):
    return {"runtime": {"self_improvement": dict(values)}}


# =================================================================== checks
def chk_c1():
    v = md.version("openminion")
    parts = tuple(int(x) for x in v.split(".")[:3] if x.isdigit())
    return parts >= (0, 1, 23), ("installed openminion==%s; merge #781 (dev 84b2b27e...) is first published "
                                 "in 0.1.23, 0.1.22 is the pre-fix negative control" % v)


def chk_c2():
    meta = md.metadata("openminion")
    urls = meta.get_all("Project-URL") or []
    def pick(prefix):
        for u in urls:
            head = u.split(",", 1)[0].strip().lower()
            if head.startswith(prefix):
                return u.split(",", 1)[1].strip()
        return ""
    doc = pick("documentation")
    repo = pick("repository")
    home = pick("homepage")
    page = doc.rstrip("/") + "/configuration-compatibility" if doc else ""
    ok = bool(doc) and doc.endswith("/docs") and bool(repo)
    return ok, ("published docs index=%s | canonical page=%s | repo=%s | homepage=%s"
                % (doc, page, repo, home))


def chk_c3():
    mds = [rel(p) for p in PKG.rglob("*") if p.is_file() and p.suffix.lower() in {".md", ".rst", ".html"}]
    return False, ("published wheel ships %d documentation files (docs/configuration-compatibility.md absent); "
                   "the published page body + relative-link integrity need the public site/repo - only "
                   "127.0.0.1 is reachable here" % len(mds))


def chk_c4():
    from openminion.base.config.runtime import SelfImprovementConfig
    fields = {f.name: f for f in dataclasses.fields(SelfImprovementConfig)}
    have = "max_applied_notes" in fields and "min_token_overlap" in fields
    dmax = dmin = None
    if have:
        dmax = fields["max_applied_notes"].default
        dmin = fields["min_token_overlap"].default
        try:
            inst = SelfImprovementConfig()
            dmax, dmin = inst.max_applied_notes, inst.min_token_overlap
        except Exception:
            pass
    ok = have and dmax == 3 and dmin == 1
    return ok, ("SelfImprovementConfig top-level fields max_applied_notes=%s min_token_overlap=%s "
                "(documented defaults 3/1)" % (dmax, dmin))


def chk_c5():
    name, si, _ = parse_si(si_payload({"max_applied_notes": 0, "min_token_overlap": 0}))
    if si is None:
        return False, "no published config parser exposing runtime.self_improvement could be called"
    vmax = getattr(si, "max_applied_notes")
    vmin = getattr(si, "min_token_overlap")
    ok = vmax == 1 and vmin == 1
    return ok, ("%s: input max=0,min=0 -> parsed max=%s min=%s (parser qualifies values below 1 up to 1)"
                % (name, vmax, vmin))


def chk_c6():
    name, si, _ = parse_si(si_payload({"enabled": True}))
    if si is None:
        return False, "no published config parser exposing runtime.self_improvement could be called"
    dmax = getattr(si, "max_applied_notes")
    dmin = getattr(si, "min_token_overlap")
    name2, si2, _ = parse_si(si_payload({"max_applied_notes": 5, "min_token_overlap": 2}))
    if si2 is None:
        return False, "no published config parser exposing runtime.self_improvement could be called"
    amax = getattr(si2, "max_applied_notes")
    amin = getattr(si2, "min_token_overlap")
    ok = dmax == 3 and dmin == 1 and amax == 5 and amin == 2
    return ok, ("%s: missing keys -> max=%s min=%s; explicit max=5,min=2 -> max=%s min=%s"
                % (name, dmax, dmin, amax, amin))


def chk_c7():
    payload = si_payload({"max_applied_notes": 4, "min_token_overlap": 2})
    name, si, full = parse_si(payload)
    if full is None:
        return False, "no published config parser exposing runtime.self_improvement could be called"
    sname, d = serialize_payload(full, payload)
    if d is not None:
        ok = d.get("max_applied_notes") == 4 and d.get("min_token_overlap") == 2
        return ok, ("%s: serializer re-emitted max_applied_notes=%s min_token_overlap=%s"
                    % (sname, d.get("max_applied_notes"), d.get("min_token_overlap")))
    src = (PKG / "base/config/parser/storage.py")
    text = src.read_text(encoding="utf-8", errors="replace") if src.exists() else ""
    ok = ('"max_applied_notes": config.self_improvement.max_applied_notes' in text
          and '"min_token_overlap": config.self_improvement.min_token_overlap' in text)
    return ok, ("serializer callable not found; verified via published source base/config/parser/storage.py "
                "re-emitting both keys: %s" % ok)


def chk_c8():
    hits = {}
    for p, t in py_sources():
        keys = [k for k in ("max_applied_notes", "min_token_overlap") if k in t]
        if keys:
            hits[rel(p)] = keys
    expected = {"base/config/runtime/__init__.py", "base/config/parser/storage.py"}
    ok = set(hits) == expected
    return ok, ("fields mentioned only in %s (dataclass + parser/serializer); no runtime consumer exists: %s"
                % (sorted(hits), set(hits) == expected))


def chk_c9():
    tok = sorted(rel(p) for p, t in py_sources() if "token_overlap" in t)
    rk = PKG / "modules/context/retrieval/ranking.py"
    rk_text = rk.read_text(encoding="utf-8", errors="replace") if rk.exists() else ""
    structural = "improvement_note" in rk_text
    no_tok = "token_overlap" not in rk_text
    ok = tok == ["base/config/parser/storage.py", "base/config/runtime/__init__.py"] and structural and no_tok
    return ok, ("token_overlap appears only in %s; ranking.py structural note selection=%s, token comparison=%s"
                % (tok, structural, not no_tok))


def chk_c10():
    hits = sorted(rel(p) for p, t in py_sources() if "_improvement_note_match_score" in t)
    ok = hits == ["modules/context/retrieval/ranking.py"]
    return ok, ("structural selector _improvement_note_match_score lives in %s" % hits)


def chk_c11():
    from openminion.modules.context.config import CONTEXT_IMPROVEMENT_NOTE_LIMIT
    bundle = PKG / "modules/context/retrieval/bundle.py"
    btext = bundle.read_text(encoding="utf-8", errors="replace") if bundle.exists() else ""
    applied = "CONTEXT_IMPROVEMENT_NOTE_LIMIT" in btext
    ok = CONTEXT_IMPROVEMENT_NOTE_LIMIT == 6 and applied
    return ok, ("effective cap owner modules/context/config.py CONTEXT_IMPROVEMENT_NOTE_LIMIT=%s, applied in "
                "bundle.py=%s (config still advertises 3)" % (CONTEXT_IMPROVEMENT_NOTE_LIMIT, applied))


def chk_c12():
    hits = []
    for p in PKG.rglob("*"):
        if not p.is_file():
            continue
        try:
            t = p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        if MERGE_REV in t or MERGE_REV[:7] in t or CONTRIB_REV[:7] in t:
            hits.append(rel(p))
    if hits:
        return True, ("published artifact carries the merge revision marker %s in %s"
                      % (MERGE_REV[:7], hits[:3]))
    return False, ("published wheel carries no source-revision marker for #781 (%s); the merge revision is "
                   "published with the repository/site only - not reachable from this sandbox" % MERGE_REV[:7])


def chk_c13():
    return False, ("routing rule 'if runtime behaviour changes, update the guidance through the context owner "
                   "rather than treating #781 as an enforcement fix' is verifiable only against the published "
                   "docs site/repo - no public network here")


run("c1", "The release under test is the first published release containing merge #781 (dev 84b2b27e...), i.e. 0.1.23.",
    chk_c1, bug_specific=True)
run("c2", "The published distribution publishes the canonical documentation index link under which the configuration-compatibility page is published.",
    chk_c2)
run("c3", "The published configuration-compatibility page preserves the top-level field names, the parser 0-to-1 qualification, the in-tree-only consumer statement, the historical selector distinction and the effective context-owner limit, with working relative links.",
    chk_c3, scope="env-missing")
run("c4", "The published source still exposes the two top-level runtime.self_improvement field names with the documented defaults 3 and 1.",
    chk_c4)
run("c5", "The published parser qualifies both fields from 0 up to 1 when the operator supplies 0.",
    chk_c5)
run("c6", "The published parser accepts larger values and falls back to the documented defaults 3 and 1 when the keys are missing.",
    chk_c6)
run("c7", "The published serializer still re-emits both inert field names, i.e. the fields remain accepted and persisted.",
    chk_c7)
run("c8", "The published source has no runtime consumer of either field: the mentions stay confined to the dataclass and the parser/serializer.",
    chk_c8)
run("c9", "The published source keeps the historical token-overlap selector unimplemented and the in-place structural tag selector in charge.",
    chk_c9)
run("c10", "The published source still matches the documented structural-selector owner modules/context/retrieval/ranking.py.",
    chk_c10)
run("c11", "The published source still matches the documented effective context-owner limit CONTEXT_IMPROVEMENT_NOTE_LIMIT=6 applied in the context bundle.",
    chk_c11)
try:
    ok12, obs12 = chk_c12()
    emit("c12", "The published artifact identifies the source revision containing merge #781 (dev 84b2b27e5915cee3e9a91d53c1fa024b3d6f47aa).",
         ok12, obs12, True, "here" if ok12 else "env-missing")
except Exception as exc:
    emit("c12", "The published artifact identifies the source revision containing merge #781 (dev 84b2b27e5915cee3e9a91d53c1fa024b3d6f47aa).",
         False, "%s: %s" % (type(exc).__name__, exc), True, "env-missing")
run("c13", "If runtime behaviour changes separately, the current guidance is updated through the context owner instead of treating the documentation merge as an enforcement fix.",
    chk_c13, scope="env-missing")
print("DONE")
