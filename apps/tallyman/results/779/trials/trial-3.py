#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #779 (merged PR #781, documentation slice).

Maintainer acceptance items:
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
import tempfile

import openminion

PKG = pathlib.Path(openminion.__file__).parent
MERGE_REV = "84b2b27e5915cee3e9a91d53c1fa024b3d6f47aa"
CONTRIB_REV = "f1121d3590a252dadeeb4dee0106473dcb1dd843"
TMPDIR = pathlib.Path(tempfile.mkdtemp(prefix="probe779-"))
DIAG = []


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
    try:
        return str(pathlib.Path(p).relative_to(PKG)).replace("\\", "/")
    except Exception:
        return str(p)


# --------------------------------------------------------------------- module discovery
def config_modules():
    mods = []
    for name in ("openminion.base.config", "openminion.base.config.runtime",
                 "openminion.base.config.parser", "openminion.base.config.parser.storage"):
        try:
            mods.append(importlib.import_module(name))
        except Exception:
            continue
    try:
        import openminion.base.config as cfgpkg
        path = getattr(cfgpkg, "__path__", None)
        if path:
            for m in pkgutil.walk_packages(path, cfgpkg.__name__ + "."):
                try:
                    mods.append(importlib.import_module(m.name))
                except Exception:
                    continue
    except Exception as exc:
        DIAG.append("walk:%s" % exc)
    uniq, seen = [], set()
    for m in mods:
        if m.__name__ in seen:
            continue
        seen.add(m.__name__)
        uniq.append(m)
    return uniq


CONFIG_MODULES = config_modules()


def module_functions(m):
    out = []
    for name in sorted(vars(m)):
        obj = getattr(m, name, None)
        if not callable(obj) or isinstance(obj, type):
            continue
        if getattr(obj, "__module__", "") != m.__name__:
            continue
        try:
            src = inspect.getsource(obj)
        except Exception:
            src = ""
        out.append((m.__name__ + "." + name, obj, src))
    return out


ALL_FUNCS = []
for _m in CONFIG_MODULES:
    ALL_FUNCS.extend(module_functions(_m))

PARSER_CANDS = [(n, f) for n, f, s in ALL_FUNCS
                if "SelfImprovementConfig(" in s or "self_improvement_payload" in s]
PARSER_FALLBACK = [(n, f) for n, f, s in ALL_FUNCS
                    if "SelfImprovementConfig(" not in s and "self_improvement_payload" not in s
                    and n.startswith("openminion.base.config.parser.")]
SER_CANDS = [(n, f) for n, f, s in ALL_FUNCS if '"max_applied_notes"' in s or "'max_applied_notes'" in s]


def call(fn, arg):
    attempts = [((arg,), {})]
    try:
        for p in inspect.signature(fn).parameters.values():
            if p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY):
                attempts.append(((), {p.name: arg}))
    except Exception:
        pass
    for a, k in attempts:
        try:
            res = fn(*a, **k)
        except Exception:
            continue
        if res is not None:
            return res
    return None


def extract_si(obj, depth=0, seen=None):
    if seen is None:
        seen = set()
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


def payload_shapes(values):
    shapes = [{"self_improvement": dict(values)},
              {"runtime": {"self_improvement": dict(values)}},
              {"storage": {}, "vector": {}, "self_improvement": dict(values)},
              dict(values)]
    toml = "[runtime.self_improvement]\n" + "\n".join("%s = %s" % (k, v) for k, v in values.items()) + "\n"
    p = TMPDIR / "probe_cfg.toml"
    p.write_text(toml, encoding="utf-8")
    shapes.append(str(p))
    return shapes


def parse_with(values):
    """Return list of (fn name, result) whose result carries a self-improvement config."""
    found = []
    for name, fn in PARSER_CANDS + PARSER_FALLBACK:
        for shape in payload_shapes(values):
            res = call(fn, shape)
            if res is None:
                continue
            if extract_si(res) is None:
                continue
            found.append((name, res))
            break
    return found


def si_class():
    for m in CONFIG_MODULES:
        for name in sorted(vars(m)):
            obj = getattr(m, name, None)
            if isinstance(obj, type) and hasattr(obj, "__dataclass_fields__"):
                if "max_applied_notes" in obj.__dataclass_fields__:
                    return obj
    return None


def runtime_config_classes():
    out = []
    for m in CONFIG_MODULES:
        for name in sorted(vars(m)):
            obj = getattr(m, name, None)
            if isinstance(obj, type) and hasattr(obj, "__dataclass_fields__"):
                if "self_improvement" in obj.__dataclass_fields__:
                    out.append(obj)
    return out


def runtime_config_with(si):
    for cls in runtime_config_classes():
        inst = None
        try:
            inst = cls()
        except Exception:
            try:
                kwargs = {f.name: None for f in dataclasses.fields(cls)
                          if f.init and f.default is dataclasses.MISSING}
                inst = cls(**kwargs)
            except Exception:
                continue
        try:
            return dataclasses.replace(inst, self_improvement=si)
        except Exception:
            continue
    return None


def text_files():
    for p in sorted(PKG.rglob("*")):
        if not p.is_file() or p.suffix.lower() in {".pyc", ".so", ".pyd", ".dll", ".exe"}:
            continue
        try:
            if p.stat().st_size > 3_000_000:
                continue
            yield p, p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue


def docs_page():
    """Locate a published configuration-compatibility page inside the installed package."""
    for p, t in text_files():
        if p.name == "configuration-compatibility.md":
            return p, t
    for p, t in text_files():
        if "configuration-compatibility" in t and "max_applied_notes" in t:
            return p, t
    return None, None


# ===================================================================== checks
def chk_c1():
    v = md.version("openminion")
    ok = v == "0.1.23"
    return ok, ("installed openminion==%s; merge #781 (dev 84b2b27e5915cee3e9a91d53c1fa024b3d6f47aa) is first "
                "published in 0.1.23, 0.1.22 is the pre-merge control" % v)


def chk_c2():
    res = parse_with({"max_applied_notes": 0, "min_token_overlap": 0})
    if not res:
        return False, ("no published parser call produced runtime.self_improvement (diag=%s)" % DIAG[:2])
    name, r = res[0]
    si = extract_si(r)
    vmax, vmin = si.max_applied_notes, si.min_token_overlap
    ok = vmax == 1 and vmin == 1
    return ok, ("%s: operator input 0/0 -> parsed max_applied_notes=%s min_token_overlap=%s "
                "(parser qualifies values below 1 up to 1)" % (name, vmax, vmin))


def chk_c3():
    res_def = parse_with({"enabled": True})
    res_big = parse_with({"max_applied_notes": 5, "min_token_overlap": 2})
    if not res_def or not res_big:
        return False, "no published parser call produced runtime.self_improvement"
    si_d = extract_si(res_def[0][1])
    si_b = extract_si(res_big[0][1])
    ok = (si_d.max_applied_notes == 3 and si_d.min_token_overlap == 1
          and si_b.max_applied_notes == 5 and si_b.min_token_overlap == 2)
    return ok, ("%s: missing keys -> %s/%s (documented defaults 3/1); explicit 5/2 -> %s/%s"
                % (res_def[0][0], si_d.max_applied_notes, si_d.min_token_overlap,
                   si_b.max_applied_notes, si_b.min_token_overlap))


def chk_c4():
    values = {"max_applied_notes": 4, "min_token_overlap": 2}
    res = parse_with(values)
    if not res:
        return False, "no published parser call produced runtime.self_improvement"
    name, r = res[0]
    si = extract_si(r)
    cands = [r]
    rc = runtime_config_with(si)
    if rc is not None:
        cands.append(rc)
    for sname, sfn in SER_CANDS:
        for arg in cands:
            out = call(sfn, arg)
            if out is None:
                continue
            d = find_dict_key(out, "max_applied_notes")
            if d is None:
                continue
            ok = d.get("max_applied_notes") == 4 and d.get("min_token_overlap") == 2
            return ok, ("%s re-emitted max_applied_notes=%s min_token_overlap=%s (still accepted and persisted)"
                        % (sname, d.get("max_applied_notes"), d.get("min_token_overlap")))
    src = PKG / "base/config/parser/storage.py"
    text = src.read_text(encoding="utf-8", errors="replace") if src.exists() else ""
    ok = ('"max_applied_notes": config.self_improvement.max_applied_notes' in text
          and '"min_token_overlap": config.self_improvement.min_token_overlap' in text)
    return ok, ("serializer callable not reachable; published source base/config/parser/storage.py re-emits both "
                "keys: %s" % ok)


def chk_c5():
    cls = si_class()
    if cls is None:
        return False, "SelfImprovementConfig dataclass not found in the published package"
    fields = {f.name: f for f in dataclasses.fields(cls)}
    if "max_applied_notes" not in fields or "min_token_overlap" not in fields:
        return False, "published %s lacks the two top-level fields: %s" % (cls.__name__, sorted(fields))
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
    for p, t in text_files():
        if p.suffix.lower() != ".py":
            continue
        keys = [k for k in ("max_applied_notes", "min_token_overlap") if k in t]
        if keys:
            hits[rel(p)] = keys
    ok = set(hits) == {"base/config/runtime/__init__.py", "base/config/parser/storage.py"}
    return ok, ("mentions confined to %s - no in-tree runtime consumer of either field exists" % sorted(hits))


def chk_c7():
    rk = PKG / "modules/context/retrieval/ranking.py"
    rtext = rk.read_text(encoding="utf-8", errors="replace") if rk.exists() else ""
    tok = sorted(rel(p) for p, t in text_files()
                 if p.suffix.lower() == ".py" and "token_overlap" in t)
    ok = ("_improvement_note_match_score" in rtext and "token_overlap" not in rtext
          and tok == ["base/config/parser/storage.py", "base/config/runtime/__init__.py"])
    return ok, ("modules/context/retrieval/ranking.py owns the structural selector "
                "_improvement_note_match_score; token_overlap still only in %s" % tok)


def chk_c8():
    from openminion.modules.context.config import CONTEXT_IMPROVEMENT_NOTE_LIMIT
    bundle = PKG / "modules/context/retrieval/bundle.py"
    btext = bundle.read_text(encoding="utf-8", errors="replace") if bundle.exists() else ""
    ok = CONTEXT_IMPROVEMENT_NOTE_LIMIT == 6 and "CONTEXT_IMPROVEMENT_NOTE_LIMIT" in btext
    return ok, ("effective owner modules/context/config.py CONTEXT_IMPROVEMENT_NOTE_LIMIT=%s, applied in "
                "modules/context/retrieval/bundle.py=%s (config still advertises 3)"
                % (CONTEXT_IMPROVEMENT_NOTE_LIMIT, "CONTEXT_IMPROVEMENT_NOTE_LIMIT" in btext))


def chk_c9():
    meta = md.metadata("openminion")
    urls = meta.get_all("Project-URL") or []

    def pick(prefix):
        for u in urls:
            if u.split(",", 1)[0].strip().lower().startswith(prefix):
                return u.split(",", 1)[1].strip()
        return ""
    doc, repo = pick("documentation"), pick("repository")
    page = doc.rstrip("/") + "/configuration-compatibility" if doc else ""
    ok = bool(doc) and doc.endswith("/docs") and bool(repo)
    return ok, ("published documentation index=%s -> canonical page %s ; repository=%s" % (doc, page, repo))


def chk_c10():
    p, t = docs_page()
    if p is None:
        return False, ("published wheel ships no configuration-compatibility page (docs/ is not packaged); "
                       "page body and relative links need the public docs site - unreachable from this sandbox")
    need = {"field names": ("max_applied_notes" in t and "min_token_overlap" in t),
            "0-to-1 qualification": any(k in t.lower() for k in ("below 1", "at least 1", "minimum of 1",
                                                                "raised to 1", "qualif", "clamp")),
            "in-tree-only consumer": any(k in t.lower() for k in ("in-tree", "no consumer", "not consumed",
                                                                  "never read", "does not read", "no runtime consumer")),
            "historical selector": any(k in t.lower() for k in ("ranking", "tool tag", "error tag", "structural")),
            "context-owner limit": ("CONTEXT_IMPROVEMENT_NOTE_LIMIT" in t
                                    or ("modules/context" in t and "6" in t))}
    missing = [k for k, v in need.items() if not v]
    links = []
    import re as _re
    for m in _re.finditer(r"\]\(([^)]+)\)", t):
        target = m.group(1)
        if target.startswith(("http://", "https://", "#", "mailto:")):
            continue
        links.append((target, (p.parent / target.split("#")[0]).exists()))
    broken = [tgt for tgt, okv in links if not okv]
    ok = not missing and not broken
    return ok, ("published page %s: %s; %d relative links, broken=%s"
                % (rel(p), "all five elements present" if not missing else "missing " + ",".join(missing),
                   len(links), broken[:3]))


def chk_c11():
    for p, t in text_files():
        if MERGE_REV in t or CONTRIB_REV in t or "84b2b27e" in t:
            return True, ("published artifact carries the #781 merge revision marker in %s" % rel(p))
    return False, ("published wheel carries no source-revision marker for #781 (%s); the revision is published "
                   "with the repository/site only - unreachable from this sandbox" % MERGE_REV[:7])


def chk_c12():
    return False, ("routing rule 'runtime behaviour changes are published through the context owner, not via this "
                   "documentation merge' must be confirmed against the live docs site - unreachable here")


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
run("c6", "The published source still has no in-tree runtime consumer of either field: the mentions stay confined to the dataclass and the parser/serializer.",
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
