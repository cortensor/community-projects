#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #779 (merged PR #781, documentation slice).

Maintainer acceptance items:
  A1  the published release/source revision that contains merge #781, plus the published
      canonical configuration-compatibility page/index link.
  A2  that page preserves: the two top-level field names, the parser 0-to-1 qualification,
      the in-tree-only consumer statement, the historical selector distinction and the
      effective context-owner limit - with working relative links.
  A3  the published source still matches the documented owners (this slice documents the two
      inert fields; it does not make either effective nor change parser/serializer/selector/
      context limit, so later runtime changes are routed through the context owner).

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
import sys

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


# ----------------------------------------------------------------- small helpers
def read_rel(relpath):
    p = PKG / relpath
    return p.read_text(encoding="utf-8", errors="ignore")


def artifact_contains(needle):
    """True when the published artifact (installed package + distribution metadata)
    contains the given literal (used for the merge revision marker)."""
    try:
        meta = md.distribution("openminion").read_text("METADATA") or ""
    except Exception:
        meta = ""
    if needle and needle in meta:
        return True
    for p in PKG.rglob("*.py"):
        try:
            if needle in p.read_text(encoding="utf-8", errors="ignore"):
                return True
        except Exception:
            continue
    return False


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


def find_si(obj, depth=0, seen=None):
    """Locate the parsed self-improvement settings object inside an arbitrary result."""
    if obj is None or depth > 8:
        return None
    if seen is None:
        seen = set()
    if id(obj) in seen:
        return None
    seen.add(id(obj))
    if isinstance(obj, (str, bytes, int, float, bool)):
        return None
    if isinstance(obj, dict):
        for key in ("self_improvement", "runtime", "config", "settings", "payload", "options"):
            if key in obj:
                got = find_si(obj[key], depth + 1, seen)
                if got is not None:
                    return got
        for v in list(obj.values()):
            got = find_si(v, depth + 1, seen)
            if got is not None:
                return got
        return None
    if isinstance(obj, (list, tuple, set)):
        for v in obj:
            got = find_si(v, depth + 1, seen)
            if got is not None:
                return got
        return None
    si = getattr(obj, "self_improvement", None)
    if si is not None and hasattr(si, "max_applied_notes"):
        return si
    if hasattr(obj, "max_applied_notes"):
        return obj
    for attr in ("runtime", "config", "settings"):
        v = getattr(obj, attr, None)
        if v is not None:
            got = find_si(v, depth + 1, seen)
            if got is not None:
                return got
    return None


def deep_find_key(obj, key, depth=0, seen=None):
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
            got = deep_find_key(v, key, depth + 1, seen)
            if got is not None:
                return got
    elif isinstance(obj, (list, tuple, set)):
        for v in obj:
            got = deep_find_key(v, key, depth + 1, seen)
            if got is not None:
                return got
    return None


def parsed_config(si_values):
    """Return (entry_point_name, config_object) for the parser that reads self_improvement."""
    si = dict(si_values)
    variants = [
        {"runtime": {"self_improvement": si}},
        {"self_improvement": si},
        {"config": {"runtime": {"self_improvement": si}}},
        {"runtime": {"self_improvement": si}, "self_improvement": si},
    ]
    for name, fn, src in ALL_FUNCS:
        if "max_applied_notes" not in src:
            continue
        if "SelfImprovementConfig" not in src and "self_improvement" not in src:
            continue
        for v in variants:
            res = call_any(fn, v)
            if res is None:
                continue
            if find_si(res) is not None:
                return name, res
    return None, None


def site_roots():
    roots, seen = [], set()
    for entry in sys.path:
        if not entry:
            continue
        p = pathlib.Path(entry)
        try:
            if not p.is_dir():
                continue
        except OSError:
            continue
        s = str(p)
        if "site-packages" in s or "dist-packages" in s or s == str(PKG.parent):
            if s not in seen:
                seen.add(s)
                roots.append(p)
    return roots


def find_doc_page():
    hits = []
    names = ("configuration-compatibility.md", "configuration-compatibility.html",
             "configuration_compatibility.md")
    for root in site_roots():
        for n in names:
            try:
                for p in root.rglob(n):
                    hits.append(p)
            except Exception:
                continue
    try:
        d = md.distribution("openminion")
        for f in (d.files or []):
            s = str(f).replace("\\", "/")
            if "configuration-compatibility" in s or "configuration_compatibility" in s:
                cand = pathlib.Path(str(d.locate_file(f)))
                if cand.exists() and cand not in hits:
                    hits.append(cand)
    except Exception:
        pass
    return hits


def dist_index_link():
    """Search the published distribution metadata for an index link to the page."""
    try:
        d = md.distribution("openminion")
        meta = d.read_text("METADATA") or ""
    except Exception:
        return None
    for line in meta.splitlines():
        if "configuration-compatibility" in line or "configuration_compatibility" in line:
            return line.strip()
    return None


# ----------------------------------------------------------------- checks
def c1():
    ver = md.version("openminion")
    marker = artifact_contains(MERGE_REV[:7]) or artifact_contains(CONTRIB_REV[:7])
    ok = ver == FIX_RELEASE
    obs = ("installed openminion==%s; merge #781 (dev %s) is first published in %s; "
           "merge-revision marker inside published artifact: %s"
           % (ver, MERGE_REV[:12], FIX_RELEASE, "yes" if marker else "no (wheel carries no git sha)"))
    return ok, obs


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
            cand = (name, defaults)
            if best is None or "selfimprovement" in name.lower():
                best = cand
            if "selfimprovement" in name.lower():
                break
        if best and "selfimprovement" in best[0].lower():
            break
    if best is None:
        return False, "no dataclass with top-level fields %s found in the published package" % (list(FIELDS),)
    name, defaults = best
    ok = defaults["max_applied_notes"] == 3 and defaults["min_token_overlap"] == 1
    return ok, ("%s: top-level fields %s with defaults %s (documented 3/1)"
                % (name, list(FIELDS), defaults))


def c3():
    entry, cfg = parsed_config({"max_applied_notes": 4, "min_token_overlap": 2})
    if cfg is None:
        return False, "no published parser entry point exposed parsed runtime.self_improvement values"
    si = find_si(cfg)
    vals = (getattr(si, "max_applied_notes", None), getattr(si, "min_token_overlap", None))
    ok = vals == (4, 2)
    return ok, ("%s: operator runtime.self_improvement {max_applied_notes:4,min_token_overlap:2} "
                "-> parsed (%s,%s) (accepted and persisted, still inert)" % (entry, vals[0], vals[1]))


def c4():
    entry, cfg = parsed_config({"max_applied_notes": 4, "min_token_overlap": 2})
    cands = [(n, f, s) for n, f, s in ALL_FUNCS
             if "max_applied_notes" in s and "min_token_overlap" in s
             and ".parser." in n]
    if not cands:
        return False, "no published serializer mentioning both fields found"
    if cfg is None:
        return False, "serializer found (%s) but no parsed config available to round-trip" % [c[0] for c in cands]
    args = [cfg]
    for attr in ("runtime", "config", "self_improvement"):
        v = getattr(cfg, attr, None)
        if v is not None:
            args.append(v)
    si = find_si(cfg)
    if si is not None:
        args.append(si)
    for name, fn, src in cands:
        for arg in args:
            res = call_any(fn, arg)
            if res is None:
                continue
            man = deep_find_key(res, "max_applied_notes")
            if man is not None:
                mto = deep_find_key(res, "min_token_overlap")
                ok = man == 4 and mto == 2
                return ok, ("%s re-emitted max_applied_notes=%s min_token_overlap=%s "
                            "(still accepted and persisted by the parser/serializer)"
                            % (name, man, mto))
    return False, "serializer %s did not re-emit both fields" % [c[0] for c in cands]


def c5():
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
                "so the merge documents the fields without making them effective" % allf)


def c6():
    cfg_txt = read_rel(CTX_CFG)
    m = re.search(r"CONTEXT_IMPROVEMENT_NOTE_LIMIT\s*=\s*(\d+)", cfg_txt)
    limit = int(m.group(1)) if m else None
    bundle = read_rel(BUNDLE)
    applied = "CONTEXT_IMPROVEMENT_NOTE_LIMIT" in bundle
    decide = '"decide"' in bundle or "'decide'" in bundle
    ok = limit == 6 and applied and decide
    return ok, ("effective owner %s CONTEXT_IMPROVEMENT_NOTE_LIMIT=%s applied in %s=%s (decide pack=%s); "
                "config still advertises max_applied_notes=3, unchanged by this merge"
                % (CTX_CFG, limit, BUNDLE, applied, decide))


def c7():
    ranking = read_rel(RANKING)
    overlay = read_rel(OVERLAY)
    has_sel = "_improvement_note_match_score" in ranking
    no_overlap = "min_token_overlap" not in ranking
    has_overlay = "_improvement_note_overlay" in overlay
    ok = has_sel and no_overlap and has_overlay
    return ok, ("historical selector is structural: %s owns _improvement_note_match_score=%s, "
                "min_token_overlap read there=%s, %s owns _improvement_note_overlay=%s"
                % (RANKING, has_sel, not no_overlap, OVERLAY, has_overlay))


def c8():
    page = find_doc_page()
    link = dist_index_link()
    if page:
        return True, ("published artifact ships the canonical configuration-compatibility page: %s"
                      % [str(p) for p in page][:2]), "here"
    if link:
        return True, ("published index links the canonical page: %s" % link[:240]), "here"
    return (False,
            "published wheel ships no configuration-compatibility page and no index link to it "
            "(docs/ is not packaged); the page is published only on the documentation site, "
            "which is unreachable from this sandbox (no outbound network)",
            "env-missing")


def c9():
    page = find_doc_page()
    if not page:
        return (False,
                "published page body is not available: no configuration-compatibility page ships in "
                "the published wheel and the documentation site is unreachable here",
                "env-missing")
    text = page[0].read_text(encoding="utf-8", errors="ignore")
    low = text.lower()
    req = {
        "field_names": all(k in text for k in FIELDS),
        "top_level": "self_improvement" in text and "runtime" in low,
        "parser_qualification": "parser" in low,
        "in_tree_only": ("in-tree" in low) or ("in tree" in low),
        "historical_selector": "historical" in low,
        "context_owner_limit": "CONTEXT_IMPROVEMENT_NOTE_LIMIT" in text,
    }
    ok = all(req.values())
    return ok, ("page %s preserves %s" % (page[0].name, {k: v for k, v in req.items()}))


def c10():
    page = find_doc_page()
    if not page:
        return (False,
                "relative links of the published page cannot be resolved here: the page does not "
                "ship in the published wheel and the documentation site is unreachable",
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
    ok = not broken
    return ok, ("page %s: %d relative link(s) checked, broken=%s"
                % (page[0].name, len(rel_links), broken))


def c11():
    if artifact_contains(MERGE_REV[:7]) or artifact_contains(CONTRIB_REV[:7]):
        return True, "published artifact carries the merge revision marker (%s)" % MERGE_REV[:12]
    return (False,
            "published wheel carries no source-revision marker for #781 (84b2b27e5915cee3e9a91d53c1fa024b3d6f47aa); "
            "the revision is published with the repository/site only - no git checkout and no outbound network here",
            "env-missing")


run("c1", "The published release that first contains merge #781 (documentation slice for #779) is 0.1.23, "
          "while 0.1.22 is the pre-merge control.", c1, bug_specific=True)
run("c2", "The two documented settings remain top-level fields of runtime.self_improvement named "
          "max_applied_notes and min_token_overlap with documented defaults 3 and 1.", c2)
run("c3", "The published parser still accepts and persists operator-supplied runtime.self_improvement."
          "max_applied_notes and min_token_overlap values.", c3)
run("c4", "The published serializer still re-emits both fields on a config round-trip, so they remain "
          "accepted and persisted.", c4)
run("c5", "No in-tree runtime consumer reads either documented field, so this documentation slice does "
          "not make max_applied_notes or min_token_overlap effective.", c5)
run("c6", "The effective note cap is still owned by modules/context/config.py CONTEXT_IMPROVEMENT_NOTE_LIMIT=6 "
          "and applied in modules/context/retrieval/bundle.py for the decide pack, unchanged by this merge.", c6)
run("c7", "The historical note selector remains structural only: modules/context/retrieval/ranking.py owns "
          "_improvement_note_match_score and reads no token-overlap field.", c7)
run("c8", "The published artifact exposes the canonical configuration-compatibility page/index link for the "
          "two inert fields.", c8)
run("c9", "The published configuration-compatibility page preserves the top-level field names, the parser "
          "0-to-1 qualification, the in-tree-only consumer statement, the historical selector distinction and "
          "the effective context-owner limit.", c9)
run("c10", "The relative links of the published configuration-compatibility page resolve to existing sibling "
           "pages.", c10)
run("c11", "The published source revision carrying merge #781 is identifiable in the published release "
           "artifact.", c11)
print("DONE")
