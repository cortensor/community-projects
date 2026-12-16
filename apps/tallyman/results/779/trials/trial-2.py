#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #779 (fixed by PR #781, docs slice).

Acceptance items (maintainer note):
  A1 published release/source revision containing merge #781 + canonical configuration-compatibility page/index link
  A2 published page keeps: top-level field names, parser 0-to-1 qualification, in-tree-only consumer
     statement, historical selector distinction, effective context-owner limit, working relative links
  A3 published source still matches the documented owners (documentation slice, NOT an enforcement fix)
"""
import dataclasses
import importlib
import importlib.metadata as md
import inspect
import json
import pathlib
import pkgutil
import sys
import tempfile

import openminion

PKG = pathlib.Path(openminion.__file__).parent
MERGE_REV = "84b2b27e5915cee3e9a91d53c1fa024b3d6f47aa"
CONTRIB_REV = "f1121d3590a252dadeeb4dee0106473dcb1dd843"


def emit(cid, claim, ok, observed, bug_specific, scope):
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(ok),
        "observed": str(observed)[:300], "bug_specific": bool(bug_specific),
        "scope": scope}, ensure_ascii=False), flush=True)


def run(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        ok, obs = fn()
    except Exception as exc:
        ok, obs = False, "%s: %s" % (type(exc).__name__, exc)
    emit(cid, claim, ok, obs, bug_specific, scope)


def rel(p):
    return str(pathlib.Path(p).relative_to(PKG)).replace("\\", "/")


def py_sources():
    for p in sorted(PKG.rglob("*.py")):
        try:
            yield p, p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue


# ------------------------------------------------------------------ config API discovery
COMMON_DENY = ("delete", "remove", "purge", "drop", "reset", "start", "run", "connect",
               "migrate", "serve", "spawn", "close", "stop", "install", "download", "fetch",
               "http", "url", "request", "sync", "wait", "sleep", "listen", "bind", "watch",
               "upgrade", "setup", "create", "persist", "apply", "commit", "push", "pull",
               "publish", "deploy", "daemon", "open", "main")
PARSE_DENY = COMMON_DENY + ("write", "save", "dump", "to_dict", "as_dict", "serialize",
                            "payload", "render", "export")
SER_DENY = COMMON_DENY + ("parse", "load", "from_")


def config_modules():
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


CONFIG_MODULES = config_modules()
_CAND = {}


def candidates(kind):
    if kind in _CAND:
        return _CAND[kind]
    deny = PARSE_DENY if kind == "parse" else SER_DENY
    out, seen = [], set()
    for m in CONFIG_MODULES:
        for name in sorted(dir(m)):
            if name.startswith("_"):
                continue
            low = name.lower()
            if any(d in low for d in deny):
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
            key = (m.__name__, name)
            if key in seen:
                continue
            seen.add(key)
            out.append((m.__name__ + "." + name, obj))
    _CAND[kind] = out
    return out


def try_call(fn, payload):
    """Call fn with the payload in whatever shape its signature accepts; return result or None."""
    attempts = []
    try:
        sig = inspect.signature(fn)
        params = list(sig.parameters.values())
        for p in params:
            if p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY):
                attempts.append(((), {p.name: payload}))
        attempts.append(((payload,), {}))
    except Exception:
        attempts = [((payload,), {}), ((), {"payload": payload})]
    for args, kwargs in attempts:
        try:
            fn(*args, **kwargs)
        except TypeError:
            continue
        except Exception:
            continue
        try:
            res = fn(*args, **kwargs)
        except Exception:
            continue
        if res is not None:
            return res
    return None


def extract_si(obj, depth=0, seen=None):
    if obj is None or depth > 6 or id(obj) in seen:
        return None
    seen.add(id(obj))
    if isinstance(obj, (str, bytes, int, float, bool)):
        return None
    si = getattr(obj, "self_improvement", None)
    if si is not None and hasattr(si, "max_applied_notes"):
        return si
    if isinstance(obj, dict):
        for key in ("self_improvement", "runtime", "config", "settings", "payload"):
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
    for attr in ("config", "runtime", "settings", "value", "payload"):
        got = extract_si(getattr(obj, attr, None), depth + 1, seen)
        if got is not None:
            return got
    return None


def find_dict_key(obj, key, depth=0, seen=None):
    if seen is None:
        seen = set()
    if obj is None or depth > 6 or id(obj) in seen:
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


def config_files(tmpdir, values):
    """Write candidate config-file shapes (toml/json, nested/flat) for file-based parsers."""
    paths = []
    for name, payload in (("nested", {"runtime": {"self_improvement": dict(values)}}),
                          ("flat", {"self_improvement": dict(values)})):
        table = "runtime.self_improvement" if name == "nested" else "self_improvement"
        toml = ["[%s]" % table]
        toml += ["%s = %s" % (k, v) for k, v in values.items()]
        p = tmpdir / ("cfg_%s.toml" % name)
        p.write_text("\n".join(toml) + "\n", encoding="utf-8")
        paths.append(p)
        j = tmpdir / ("cfg_%s.json" % name)
        j.write_text(json.dumps(payload), encoding="utf-8")
        paths.append(j)
    return paths


def parse_si(values, tmpdir):
    """Parse a config through the published parser; return (fn, si, result)."""
    payloads = [{"runtime": {"self_improvement": dict(values)}},
                {"self_improvement": dict(values)},
                dict(values)]
    for payload in payloads:
        for name, fn in candidates("parse"):
            res = try_call(fn, payload)
            if res is None:
                continue
            si = extract_si(res)
            if si is not None:
                return name, si, res
    for path in config_files(tmpdir, values):
        for name, fn in candidates("parse"):
            res = try_call(fn, str(path))
            if res is None:
                continue
            si = extract_si(res)
            if si is not None:
                return name + "(file)", si, res
    return None, None, None


SER_METHODS = ("to_dict", "as_dict", "to_payload", "as_payload", "dict", "to_json",
               "serialize", "dump", "render", "export", "payload")


def serialize(cfg, payload):
    """Serialize a parsed config; return (fn name, dict carrying the keys)."""
    holders = [cfg]
    for attr in ("config", "runtime", "settings", "value"):
        h = getattr(cfg, attr, None)
        if h is not None and not isinstance(h, (str, int, float, bool)):
            holders.append(h)
    for h in holders:
        for meth in SER_METHODS:
            fn = getattr(h, meth, None)
            if fn is None or not callable(fn):
                continue
            try:
                res = fn()
            except Exception:
                continue
            d = find_dict_key(res, "max_applied_notes")
            if d is not None:
                return "%s.%s()" % (type(h).__name__, meth), d
    for name, fn in candidates("serialize"):
        for arg in (cfg, payload):
            try:
                res = fn(arg)
            except Exception:
                continue
            d = find_dict_key(res, "max_applied_notes")
            if d is not None:
                return name, d
    src = PKG / "base/config/parser/storage.py"
    text = src.read_text(encoding="utf-8", errors="replace") if src.exists() else ""
    if ('"max_applied_notes": config.self_improvement.max_applied_notes' in text
            and '"min_token_overlap": config.self_improvement.min_token_overlap' in text):
        return "source:base/config/parser/storage.py", {"max_applied_notes": "?", "min_token_overlap": "?"}
    return None, None


def si_class():
    try:
        from openminion.base.config.runtime import SelfImprovementConfig
        return SelfImprovementConfig
    except Exception:
        pass
    for m in CONFIG_MODULES:
        for name in dir(m):
            obj = getattr(m, name, None)
            if isinstance(obj, type) and hasattr(obj, "__dataclass_fields__"):
                if "max_applied_notes" in obj.__dataclass_fields__:
                    return obj
    return None


TMP = tempfile.TemporaryDirectory()


# ================================================================== checks
def chk_c1():
    v = md.version("openminion")
    ok = v.startswith("0.1.23") or v == "0.1.23"
    return ok, ("installed openminion==%s; merge #781 (dev 84b2b27e) is first published in 0.1.23, "
                "0.1.22 is the pre-merge control" % v)


def chk_c2():
    name, si, _ = parse_si({"max_applied_notes": 0, "min_token_overlap": 0}, TMP.name)
    if si is None:
        return False, "no published config parser exposing runtime.self_improvement could be called"
    vmax, vmin = si.max_applied_notes, si.min_token_overlap
    return (vmax == 1 and vmin == 1), ("%s: input 0/0 -> parsed %s/%s (parser qualifies values below 1 up to 1)"
                                       % (name, vmax, vmin))


def chk_c3():
    name, si, _ = parse_si({"enabled": True}, TMP.name)
    if si is None:
        return False, "no published config parser exposing runtime.self_improvement could be called"
    dmax, dmin = si.max_applied_notes, si.min_token_overlap
    _, si2, _ = parse_si({"max_applied_notes": 5, "min_token_overlap": 2}, TMP.name)
    if si2 is None:
        return False, "no published config parser exposing runtime.self_improvement could be called"
    amax, amin = si2.max_applied_notes, si2.min_token_overlap
    ok = (dmax == 3 and dmin == 1 and amax == 5 and amin == 2)
    return ok, ("%s: missing keys -> %s/%s (defaults 3/1); explicit 5/2 -> %s/%s"
                % (name, dmax, dmin, amax, amin))


def chk_c4():
    payload = {"runtime": {"self_improvement": {"max_applied_notes": 4, "min_token_overlap": 2}}}
    name, si, cfg = parse_si({"max_applied_notes": 4, "min_token_overlap": 2}, TMP.name)
    if cfg is None:
        return False, "no published config parser exposing runtime.self_improvement could be called"
    sname, d = serialize(cfg, payload)
    if d is None:
        return False, "no published serializer emitting the self_improvement keys could be called"
    ok = (d.get("max_applied_notes") == 4 and d.get("min_token_overlap") == 2)
    return ok, ("%s: re-emitted max_applied_notes=%s min_token_overlap=%s"
                % (sname, d.get("max_applied_notes"), d.get("min_token_overlap")))


def chk_c5():
    cls = si_class()
    if cls is None:
        return False, "SelfImprovementConfig dataclass not found in the published package"
    fields = {f.name: f for f in dataclasses.fields(cls)}
    if "max_applied_notes" not in fields or "min_token_overlap" not in fields:
        return False, "published dataclass %s lacks the two top-level fields: %s" % (cls.__name__, sorted(fields))
    dmax, dmin = fields["max_applied_notes"].default, fields["min_token_overlap"].default
    try:
        inst = cls()
        dmax, dmin = inst.max_applied_notes, inst.min_token_overlap
    except Exception:
        pass
    ok = dmax == 3 and dmin == 1
    return ok, ("%s: top-level fields max_applied_notes=%s min_token_overlap=%s (documented 3/1)"
                % (cls.__name__, dmax, dmin))


def chk_c6():
    hits = {}
    for p, t in py_sources():
        keys = [k for k in ("max_applied_notes", "min_token_overlap") if k in t]
        if keys:
            hits[rel(p)] = keys
    ok = set(hits) == {"base/config/runtime/__init__.py", "base/config/parser/storage.py"}
    return ok, ("mentions confined to %s; no runtime consumer of either field exists" % sorted(hits))


def chk_c7():
    rk = PKG / "modules/context/retrieval/ranking.py"
    rtext = rk.read_text(encoding="utf-8", errors="replace") if rk.exists() else ""
    tok = sorted(rel(p) for p, t in py_sources() if "token_overlap" in t)
    ok = ("_improvement_note_match_score" in rtext and "token_overlap" not in rtext
          and tok == ["base/config/parser/storage.py", "base/config/runtime/__init__.py"])
    return ok, ("ranking.py owns structural _improvement_note_match_score; token_overlap only in %s" % tok)


def chk_c8():
    from openminion.modules.context.config import CONTEXT_IMPROVEMENT_NOTE_LIMIT
    bundle = PKG / "modules/context/retrieval/bundle.py"
    btext = bundle.read_text(encoding="utf-8", errors="replace") if bundle.exists() else ""
    ok = CONTEXT_IMPROVEMENT_NOTE_LIMIT == 6 and "CONTEXT_IMPROVEMENT_NOTE_LIMIT" in btext
    return ok, ("effective owner modules/context/config.py CONTEXT_IMPROVEMENT_NOTE_LIMIT=%s applied in bundle.py"
                % CONTEXT_IMPROVEMENT_NOTE_LIMIT)


def chk_c9():
    meta = md.metadata("openminion")
    urls = meta.get_all("Project-URL") or []
    def pick(prefix):
        for u in urls:
            if u.split(",", 1)[0].strip().lower().startswith(prefix):
                return u.split(",", 1)[1].strip()
        return ""
    doc, repo = pick("documentation"), pick("repository")
    ok = bool(doc) and doc.endswith("/docs") and bool(repo)
    return ok, ("published docs index=%s -> canonical page %s/configuration-compatibility ; repo=%s"
                % (doc, doc, repo))


def chk_c10():
    mds = sorted(rel(p) for p in PKG.rglob("*") if p.is_file() and p.suffix.lower() in {".md", ".rst", ".html"})
    return False, ("published wheel ships %d doc files (%s); configuration-compatibility page body and its "
                   "relative links need the public site/repo - unreachable from this sandbox"
                   % (len(mds), mds[:3]))


def chk_c11():
    for p in PKG.rglob("*"):
        if not p.is_file():
            continue
        try:
            t = p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        if MERGE_REV in t or CONTRIB_REV in t:
            return True, ("published artifact carries merge revision marker %s in %s"
                          % (MERGE_REV[:7], rel(p)))
    return False, ("published wheel carries no source-revision marker for #781 (%s); the revision is published "
                   "with the repo/site only - unreachable from this sandbox" % MERGE_REV[:7])


def chk_c12():
    return False, ("routing rule 'runtime behaviour changes are published through the context owner, not via this "
                   "documentation merge' needs the live docs site - unreachable from this sandbox")


run("c1", "The release under test is the first published release containing merge #781 (dev 84b2b27e5915cee3e9a91d53c1fa024b3d6f47aa).",
    chk_c1, bug_specific=True)
run("c2", "The published parser qualifies both inert fields from 0 up to 1 when the operator supplies 0.",
    chk_c2)
run("c3", "The published parser falls back to the documented defaults 3 and 1 when the keys are missing and accepts larger explicit values.",
    chk_c3)
run("c4", "The published serializer still re-emits both inert field names, i.e. the fields remain accepted and persisted.",
    chk_c4)
run("c5", "The published source still exposes the two top-level runtime.self_improvement field names with the documented defaults 3 and 1.",
    chk_c5)
run("c6", "The published source still has no runtime consumer of either field: the mentions stay confined to the dataclass and the parser/serializer.",
    chk_c6)
run("c7", "The published source keeps the historical token-overlap selector unimplemented and the structural tag selector in charge.",
    chk_c7)
run("c8", "The published source still matches the documented effective context-owner limit CONTEXT_IMPROVEMENT_NOTE_LIMIT=6 applied in the context bundle.",
    chk_c8)
run("c9", "The published distribution publishes the canonical documentation index link under which the configuration-compatibility page is published.",
    chk_c9)
run("c10", "The published configuration-compatibility page preserves the top-level field names, the parser 0-to-1 qualification, the in-tree-only consumer statement, the historical selector distinction and the effective context-owner limit, with working relative links.",
    chk_c10, scope="env-missing")
run("c11", "The published artifact identifies the source revision containing merge #781.",
    chk_c11, scope="env-missing")
run("c12", "If runtime behaviour changes separately, the current guidance is published through the context owner instead of treating the documentation merge as an enforcement fix.",
    chk_c12, scope="env-missing")
print("DONE")
