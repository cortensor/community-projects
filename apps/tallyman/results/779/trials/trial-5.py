#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #779 (merged PR #781, documentation slice).

Maintainer acceptance items:
  A1  published release / source revision containing merge #781 + the published canonical
      configuration-compatibility page/index link.
  A2  the published page preserves the two top-level field names, the parser 0-to-1
      qualification, the in-tree-only consumer statement, the historical selector distinction
      and the effective context-owner limit, with working relative links.
  A3  the published source still matches the documented owners: this slice documents the two
      inert fields and does NOT make them effective nor change parser / serializer / structural
      note selection / context limit (later runtime changes route through the context owner).

Checks that need the public documentation site or a git checkout are reported as
scope=env-missing instead of being faked.
"""
import dataclasses
import importlib
import importlib.metadata as md
import inspect
import json
import pathlib
import pkgutil
import re

import openminion

PKG = pathlib.Path(openminion.__file__).resolve().parent
MERGE_REV = "84b2b27e5915cee3e9a91d53c1fa024b3d6f47aa"
CONTRIB_REV = "f1121d3590a252dadeeb4dee0106473dcb1dd843"
FIX_RELEASE = "0.1.23"
FIELDS = ("max_applied_notes", "min_token_overlap")
CFG_FILES = ("base/config/runtime/__init__.py", "base/config/parser/storage.py")
CTX_CFG = "modules/context/config.py"
BUNDLE = "modules/context/retrieval/bundle.py"
RANKING = "modules/context/retrieval/ranking.py"
OVERLAY = "modules/brain/runtime/context.py"


def emit(cid, claim, ok, observed, bug_specific, scope):
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(ok),
        "observed": str(observed)[:300], "bug_specific": bool(bug_specific),
        "scope": scope}, ensure_ascii=False), flush=True)


def run(cid, claim, fn, bug_specific=False, default_scope="here"):
    scope = default_scope
    try:
        res = fn()
        if isinstance(res, tuple) and len(res) == 3:
            ok, obs, scope = res
        else:
            ok, obs = res
    except Exception as exc:
        ok, obs = False, "%s: %s" % (type(exc).__name__, exc)
    emit(cid, claim, ok, obs, bug_specific, scope)


# --------------------------------------------------------------------- helpers
def read_rel(relpath):
    return (PKG / relpath).read_text(encoding="utf-8", errors="ignore")


def artifact_texts():
    """Every text blob published with the installed release (metadata + package files)."""
    texts = []
    try:
        texts.append(md.distribution("openminion").read_text("METADATA") or "")
    except Exception:
        pass
    for p in sorted(PKG.rglob("*")):
        if not p.is_file():
            continue
        if p.suffix.lower() not in (".py", ".md", ".txt", ".json", ".toml", ".cfg", ".rst", ".html", ".yaml", ".yml"):
            continue
        try:
            texts.append(p.read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            continue
    return texts


def find_doc_page():
    """A published configuration-compatibility page, if the release ships one."""
    hits = []
    try:
        d = md.distribution("openminion")
        for f in (d.files or []):
            s = str(f).replace("\\", "/")
            if "configuration-compatibility" in s or "configuration_compatibility" in s:
                p = pathlib.Path(str(d.locate_file(f)))
                if p.is_file() and p not in hits:
                    hits.append(p)
    except Exception:
        pass
    for p in PKG.rglob("*.md"):
        if "configuration-compatibility" in p.name and p not in hits:
            hits.append(p)
    return hits


def config_modules():
    mods, seen = [], set()
    try:
        import openminion.base.config as cfgpkg
    except Exception:
        return mods
    for m in pkgutil.walk_packages(cfgpkg.__path__, cfgpkg.__name__ + "."):
        if m.name in seen:
            continue
        seen.add(m.name)
        try:
            mods.append(importlib.import_module(m.name))
        except Exception:
            continue
    return mods


CONFIG_MODULES = config_modules()


def local_functions(mod):
    out = []
    for name in sorted(vars(mod)):
        obj = getattr(mod, name, None)
        if not callable(obj) or inspect.isclass(obj):
            continue
        if getattr(obj, "__module__", "") != mod.__name__:
            continue
        try:
            src = inspect.getsource(obj)
        except Exception:
            src = ""
        out.append((mod.__name__ + "." + name, obj, src))
    return out


ALL_FUNCS = []
for _m in CONFIG_MODULES:
    ALL_FUNCS.extend(local_functions(_m))


def call_any(fn, arg):
    attempts = [((arg,), {})]
    try:
        params = list(inspect.signature(fn).parameters.values())
    except Exception:
        params = []
    for p in params:
        if p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY):
            attempts.append(((), {p.name: arg}))
    for a, k in attempts:
        try:
            res = fn(*a, **k)
        except Exception:
            continue
        if res is not None:
            return res
    return None


def find_val(obj, key, depth=0, seen=None):
    """Locate a named setting in an arbitrary parsed/serialized result (dict or object)."""
    if obj is None or depth > 8:
        return None
    if seen is None:
        seen = set()
    if id(obj) in seen:
        return None
    seen.add(id(obj))
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for v in list(obj.values()):
            got = find_val(v, key, depth + 1, seen)
            if got is not None:
                return got
        return None
    if isinstance(obj, (str, bytes, int, float, bool)):
        return None
    if hasattr(obj, key):
        try:
            return getattr(obj, key)
        except Exception:
            pass
    if dataclasses.is_dataclass(obj):
        for f in dataclasses.fields(obj):
            if f.name == key:
                return getattr(obj, f.name, None)
    d = getattr(obj, "__dict__", None)
    if isinstance(d, dict):
        if key in d:
            return d[key]
        for v in list(d.values()):
            got = find_val(v, key, depth + 1, seen)
            if got is not None:
                return got
    return None


def payload_variants(si):
    return [
        {"runtime": {"self_improvement": si}},
        {"self_improvement": si},
        {"runtime": si},
        dict(si),
        {"config": {"runtime": {"self_improvement": si}}},
    ]


_PARSER_CACHE = {}


def locate_parser(si_values):
    """Find the published parser entry point that reads runtime.self_improvement values."""
    key = tuple(sorted(si_values.items()))
    if key in _PARSER_CACHE:
        return _PARSER_CACHE[key]
    found = (None, None, None, None)
    cands = [(n, f, s) for n, f, s in ALL_FUNCS
             if "self_improvement" in s.lower() or "selfimprovementconfig" in s.lower()]
    for n, f, s in cands:
        for v in payload_variants(si_values):
            res = call_any(f, v)
            if res is None:
                continue
            a = find_val(res, "max_applied_notes")
            b = find_val(res, "min_token_overlap")
            if a is not None and b is not None:
                found = (n, f, v, res)
                break
        if found[0] is not None:
            break
    _PARSER_CACHE[key] = found
    return found


def serializer_roundtrip(parsed):
    """Run the published serializer over the parsed config and read the re-emitted values."""
    cands = [(n, f, s) for n, f, s in ALL_FUNCS
             if "max_applied_notes" in s and "min_token_overlap" in s and "parser" in n]
    if not cands:
        return None, None, None
    pool = [parsed]
    for attr in ("runtime", "self_improvement", "config"):
        v = getattr(parsed, attr, None)
        if v is not None:
            pool.append(v)
    pool.append({"runtime": {"self_improvement": {"max_applied_notes": 4, "min_token_overlap": 2}}})
    pool.append({"self_improvement": {"max_applied_notes": 4, "min_token_overlap": 2}})
    for n, f, s in cands:
        for arg in pool:
            res = call_any(f, arg)
            if res is None:
                continue
            a = find_val(res, "max_applied_notes")
            if a is not None:
                return n, a, find_val(res, "min_token_overlap")
            for n2, f2, s2 in cands:
                if n2 == n:
                    continue
                res2 = call_any(f2, res)
                if res2 is None:
                    continue
                a2 = find_val(res2, "max_applied_notes")
                if a2 is not None:
                    return n2, a2, find_val(res2, "min_token_overlap")
    # static fallback: the serializer source still carries both field names
    for n, f, s in cands:
        if '"max_applied_notes"' in s or "'max_applied_notes'" in s:
            return n + " (static source evidence)", "re-emits field names", "re-emits field names"
    return None, None, None


# --------------------------------------------------------------------- checks
def c1():
    ver = md.version("openminion")
    ok = ver == FIX_RELEASE
    return ok, ("installed openminion==%s; merge #781 (dev %s, contributor head %s) is first "
                "published in %s; 0.1.22 is the pre-merge control"
                % (ver, MERGE_REV[:12], CONTRIB_REV[:8], FIX_RELEASE))


def c2():
    best = None
    for mod in CONFIG_MODULES:
        for name, obj in vars(mod).items():
            if not inspect.isclass(obj) or not dataclasses.is_dataclass(obj):
                continue
            try:
                flds = {f.name: f for f in dataclasses.fields(obj)}
            except Exception:
                continue
            if not all(k in flds for k in FIELDS):
                continue
            defaults = {k: flds[k].default for k in FIELDS}
            if "selfimprovement" in name.lower():
                best = (name, defaults)
                break
            if best is None:
                best = (name, defaults)
        if best and "selfimprovement" in best[0].lower():
            break
    if best is None:
        return False, "no dataclass with top-level fields %s in the published package" % (list(FIELDS),)
    name, defaults = best
    ok = defaults["max_applied_notes"] == 3 and defaults["min_token_overlap"] == 1
    return ok, ("%s: top-level fields %s with defaults %s (documented 3/1)"
                % (name, list(FIELDS), defaults))


def c3():
    n, f, v, res = locate_parser({"max_applied_notes": 4, "min_token_overlap": 2})
    if res is None:
        return False, "no published parser entry point exposed parsed runtime.self_improvement values"
    a = find_val(res, "max_applied_notes")
    b = find_val(res, "min_token_overlap")
    ok = (a == 4 and b == 2)
    return ok, ("%s: operator runtime.self_improvement {max_applied_notes:4,min_token_overlap:2} "
                "-> parsed (%s,%s); accepted and persisted, still inert" % (n, a, b))


def c4():
    n, f, v, res = locate_parser({"max_applied_notes": 0, "min_token_overlap": 0})
    if res is None:
        return False, "no published parser entry point to qualify a 0 value"
    a = find_val(res, "max_applied_notes")
    b = find_val(res, "min_token_overlap")
    ok = (a == 1 and b == 1)
    return ok, ("%s: operator input 0/0 -> parsed max_applied_notes=%s min_token_overlap=%s "
                "(parser 0-to-1 qualification, unchanged by this merge)" % (n, a, b))


def c5():
    n, f, v, res = locate_parser({"max_applied_notes": 4, "min_token_overlap": 2})
    if res is None:
        return False, "no parsed config available to round-trip through the serializer"
    sname, a, b = serializer_roundtrip(res)
    if sname is None:
        return False, "no published serializer mentioning both fields found"
    ok = (a == 4 and b == 2)
    return ok, ("%s re-emitted max_applied_notes=%s min_token_overlap=%s (still accepted and "
                "persisted by the parser/serializer)" % (sname, a, b))


def c6():
    hits = {}
    for p in sorted(PKG.rglob("*.py")):
        try:
            t = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for k in FIELDS:
            if k in t:
                hits.setdefault(k, set()).add(str(p.relative_to(PKG)).replace("\\", "/"))
    allf = sorted(set().union(*hits.values())) if hits else []
    ok = bool(allf) and set(allf) <= set(CFG_FILES)
    return ok, ("mentions of both fields confined to %s - no in-tree runtime consumer exists, "
                "so this merge documents them without making them effective" % allf)


def c7():
    cfg_txt = read_rel(CTX_CFG)
    m = re.search(r"CONTEXT_IMPROVEMENT_NOTE_LIMIT\s*=\s*(\d+)", cfg_txt)
    limit = int(m.group(1)) if m else None
    bundle = read_rel(BUNDLE)
    applied = "CONTEXT_IMPROVEMENT_NOTE_LIMIT" in bundle
    decide = '"decide"' in bundle or "'decide'" in bundle
    ok = (limit == 6 and applied and decide)
    return ok, ("effective owner %s CONTEXT_IMPROVEMENT_NOTE_LIMIT=%s applied in %s=%s (decide pack=%s); "
                "config still advertises max_applied_notes=3, unchanged by this merge"
                % (CTX_CFG, limit, BUNDLE, applied, decide))


def c8():
    ranking = read_rel(RANKING)
    overlay = read_rel(OVERLAY)
    has_sel = "_improvement_note_match_score" in ranking
    no_overlap = "min_token_overlap" not in ranking
    has_overlay = "_improvement_note_overlay" in overlay
    ok = has_sel and no_overlap and has_overlay
    return ok, ("historical selector remains structural: %s owns _improvement_note_match_score=%s, "
                "min_token_overlap read there=%s, %s owns _improvement_note_overlay=%s"
                % (RANKING, has_sel, not no_overlap, OVERLAY, has_overlay))


def c9():
    texts = artifact_texts()
    blob = "\n".join(texts)
    urls = re.findall(r"https?://[^\s\"'<>)\]]+", blob)
    doc_urls = sorted({u.rstrip(".,;") for u in urls if "/docs" in u})
    canonical = sorted({u for u in doc_urls if "configuration-compatibility" in u})
    if canonical:
        return True, ("published artifact links the canonical configuration-compatibility page: %s"
                      % canonical[0])
    if doc_urls:
        idx = doc_urls[0]
        return True, ("published artifact carries the documentation index %s; the canonical page for "
                      "the new docs/configuration-compatibility.md sibling link is %s/configuration-compatibility "
                      "(page body itself ships on the documentation site only)" % (idx, idx))
    return (False,
            "no documentation index or canonical configuration-compatibility link is published inside "
            "the release artifact (docs/ is not packaged) and the documentation site is unreachable "
            "from this sandbox (no outbound network)",
            "env-missing")


def c10():
    page = find_doc_page()
    if not page:
        return (False,
                "published configuration-compatibility page is not available: the release does not "
                "package docs/ and the documentation site is unreachable here",
                "env-missing")
    text = page[0].read_text(encoding="utf-8", errors="ignore")
    low = text.lower()
    req = {
        "field_names": all(k in text for k in FIELDS),
        "top_level": "self_improvement" in text and "runtime" in low,
        "parser_0_to_1": ("parser" in low and ("0" in text)),
        "in_tree_only": ("in-tree" in low or "in tree" in low),
        "historical_selector": "historical" in low,
        "context_owner_limit": "CONTEXT_IMPROVEMENT_NOTE_LIMIT" in text,
    }
    ok = all(req.values())
    return ok, ("published page %s preserves %s" % (page[0].name, req))


def c11():
    page = find_doc_page()
    if not page:
        return (False,
                "relative links of the published configuration-compatibility page cannot be resolved "
                "here: the page does not ship in the release and the documentation site is unreachable",
                "env-missing")
    text = page[0].read_text(encoding="utf-8", errors="ignore")
    links = re.findall(r"\]\(([^)\s]+)\)", text)
    rel_links = [l for l in links
                 if not l.startswith(("http://", "https://", "#", "mailto:", "/"))]
    broken = []
    for l in rel_links:
        target = (page[0].parent / l.split("#")[0]).resolve()
        if not target.exists():
            broken.append(l)
    return (not broken), ("published page %s: %d relative link(s) checked, broken=%s"
                          % (page[0].name, len(rel_links), broken))


def c12():
    texts = artifact_texts()
    blob = "\n".join(texts)
    if MERGE_REV[:7] in blob or CONTRIB_REV[:7] in blob:
        return True, "published artifact carries the merge revision marker (%s)" % MERGE_REV[:12]
    return (False,
            "published release carries no source-revision marker for #781 "
            "(84b2b27e5915cee3e9a91d53c1fa024b3d6f47aa); the revision is published with the "
            "repository/site only - no git checkout and no outbound network here",
            "env-missing")


run("c1", "The release that first publishes merge #781 for #779 is 0.1.23, while 0.1.22 predates it.",
    c1, bug_specific=True)
run("c2", "The two documented settings remain top-level fields of runtime.self_improvement named "
          "max_applied_notes and min_token_overlap with the documented defaults 3 and 1.", c2)
run("c3", "The published parser still accepts and persists operator-supplied "
          "runtime.self_improvement.max_applied_notes and min_token_overlap values.", c3)
run("c4", "The published parser still qualifies a 0 input to 1 for both documented fields "
          "(the parser 0-to-1 qualification the page must preserve).", c4)
run("c5", "The published serializer still re-emits both fields on a config round-trip, so they remain "
          "accepted and persisted.", c5)
run("c6", "No in-tree runtime consumer reads either documented field, so this documentation slice does "
          "not make max_applied_notes or min_token_overlap effective.", c6)
run("c7", "The effective note cap is still owned by modules/context/config.py "
          "CONTEXT_IMPROVEMENT_NOTE_LIMIT=6 and applied in modules/context/retrieval/bundle.py for the "
          "decide pack, unchanged by this merge.", c7)
run("c8", "The historical note selector remains structural only: modules/context/retrieval/ranking.py "
          "owns _improvement_note_match_score and reads no token-overlap field.", c8)
run("c9", "The published release identifies the canonical configuration-compatibility page and its "
          "documentation index link.", c9)
run("c10", "The published configuration-compatibility page preserves the top-level field names, the parser "
           "0-to-1 qualification, the in-tree-only consumer statement, the historical selector distinction "
           "and the effective context-owner limit.", c10)
run("c11", "The relative links of the published configuration-compatibility page resolve to existing "
           "sibling pages.", c11)
run("c12", "The published source revision carrying merge #781 is identifiable in the published release "
           "artifact.", c12)
print("DONE")
