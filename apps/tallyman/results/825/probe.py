"""Release-acceptance probe for openminion issue #825 (RepoMapCache)."""

import hashlib
import importlib
import importlib.metadata
import inspect
import json
import tempfile
from dataclasses import fields, replace
from pathlib import Path

from openminion.modules.context.repo_map.cache import RepoMapCache
from openminion.modules.context.repo_map.config import RepoMapConfig
from openminion.modules.context.repo_map.parser import AstRepoMapBuilder
from openminion.modules.context.repo_map.section import build_repo_map_section


def _sig(symbols):
    return sorted((Path(s.path).as_posix(), s.name, s.kind, s.line_number) for s in symbols)


def _paths(symbols):
    return sorted({Path(s.path).as_posix() for s in symbols})


def _names(symbols):
    return sorted({s.name for s in symbols})


def _write(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def _repo(root):
    _write(root / "top.py", "def top_fn():\n    return 1\n")
    _write(root / "pkg" / "sub.py", "class SubClass:\n    pass\n")
    _write(root / "pkg" / "deep" / "leaf.py", "def leaf_fn(a):\n    return a\n")


def _cfg(**kw):
    try:
        names = {f.name for f in fields(RepoMapConfig)}
    except Exception:
        names = set(kw)
    filtered = {k: v for k, v in kw.items() if k in names} if names else dict(kw)
    try:
        return RepoMapConfig(**filtered)
    except Exception:
        cfg = RepoMapConfig()
        for k, v in filtered.items():
            try:
                setattr(cfg, k, v)
            except Exception:
                pass
        return cfg


class _VersionedBuilder:
    """Builder that also advertises its own parser_version."""

    def __init__(self, base, marker, parser_version):
        self.base = base
        self.marker = marker
        self.parser_version = parser_version
        self.calls = 0

    def parse(self, root):
        self.calls += 1
        m = self.base.parse(root)
        syms = tuple(replace(s, name=self.marker) for s in m.symbols)
        return replace(m, symbols=syms)


class _ParseOnlyBuilder:
    """Builder exposing only parse() - the supported minimum interface."""

    def __init__(self, base):
        self.base = base
        self.calls = 0

    def parse(self, root):
        self.calls += 1
        return self.base.parse(root)


def c1_identity():
    import openminion
    try:
        ver = importlib.metadata.version("openminion")
    except Exception:
        ver = str(getattr(openminion, "__version__", "unknown"))
    mod = importlib.import_module("openminion.modules.context.repo_map.cache")
    fpath = Path(mod.__file__).resolve()
    in_site = "site-packages" in str(fpath)
    src = inspect.getsource(mod.RepoMapCache)
    markers = [m for m in ("cached_symbols", "parse_file") if m in src]
    cwd = Path.cwd()
    checkout = (cwd / ".git").exists() or (cwd / "src").exists()
    ok = bool(ver) and in_site and not checkout
    return ok, "v=%s site=%s chk=%s mk=%s" % (
        ver, in_site, checkout, "|".join(markers) or "none")


def c2_nested_symbols():
    root = Path(tempfile.mkdtemp(prefix="rmp_"))
    _repo(root)
    rm = RepoMapCache().refresh(root, builder=AstRepoMapBuilder())
    paths = _paths(rm.symbols)
    names = _names(rm.symbols)
    ok = {"pkg/sub.py", "pkg/deep/leaf.py", "top.py"}.issubset(set(paths)) and {
        "top_fn", "SubClass", "leaf_fn"}.issubset(set(names))
    return ok, "n=%d names=%s" % (len(rm.symbols), ",".join(names))


def c3_refresh_matches_direct():
    root = Path(tempfile.mkdtemp(prefix="rmp_"))
    _repo(root)
    b = AstRepoMapBuilder()
    rm = RepoMapCache().refresh(root, builder=b)
    direct = b.parse(root)
    ok = tuple(rm.symbols) == tuple(direct.symbols)
    return ok, "eq=%s n=%d/%d" % (ok, len(rm.symbols), len(direct.symbols))


def c4_root_to_subroot_paths():
    root = Path(tempfile.mkdtemp(prefix="rmp_"))
    _repo(root)
    b = AstRepoMapBuilder()
    rm = RepoMapCache().refresh(root, builder=b)
    rp = set(_paths(rm.symbols))
    dp = set(_paths(b.parse(root).symbols))
    ok = rp == dp and "pkg/deep/leaf.py" in rp
    return ok, "eq=%s deepest=%s" % (rp == dp, "pkg/deep/leaf.py" in rp)


def c5_save_load_refresh():
    root = Path(tempfile.mkdtemp(prefix="rmp_"))
    _repo(root)
    b = AstRepoMapBuilder()
    cache = RepoMapCache()
    cache.refresh(root, builder=b)
    cf = Path(tempfile.mkdtemp(prefix="rmp_cache_")) / "repo_map_cache.json"
    cache.save_to(cf)
    payload = json.loads(cf.read_text(encoding="utf-8"))
    loaded = RepoMapCache.load_from(cf)
    rm = loaded.refresh(root, builder=b)
    direct = b.parse(root)
    ok = len(rm.symbols) > 0 and _sig(rm.symbols) == _sig(direct.symbols)
    return ok, "keys=%s n=%d/%d" % (
        ",".join(sorted(payload.keys())), len(rm.symbols), len(direct.symbols))


def c6_section_equality():
    root = Path(tempfile.mkdtemp(prefix="rmp_"))
    _repo(root)
    cfg = _cfg(enabled=True, token_budget=8000)
    direct_sec = build_repo_map_section(root, config=cfg)
    cache = RepoMapCache()
    cache.refresh(root, builder=AstRepoMapBuilder())
    cached_sec = build_repo_map_section(root, config=cfg, cache=cache)
    ok = bool(direct_sec) and cached_sec == direct_sec
    return ok, "eq=%s len=%d/%d" % (cached_sec == direct_sec, len(cached_sec), len(direct_sec))


def c7_legacy_cache_invalidation():
    root = Path(tempfile.mkdtemp(prefix="rmp_"))
    _repo(root)
    b = AstRepoMapBuilder()
    entries = {}
    for f in sorted(root.rglob("*.py")):
        entries[str(f)] = hashlib.sha256(f.read_bytes()).hexdigest()
    pv = getattr(b, "parser_version", None) or RepoMapCache().parser_version
    payload = {"parser_version": pv, "root": str(root.resolve()), "entries": entries}
    cf = Path(tempfile.mkdtemp(prefix="rmp_cache_")) / "legacy_cache.json"
    cf.write_text(json.dumps(payload), encoding="utf-8")
    loaded = RepoMapCache.load_from(cf)
    rm = loaded.refresh(root, builder=b)
    direct = b.parse(root)
    ok = len(rm.symbols) > 0 and _sig(rm.symbols) == _sig(direct.symbols)
    return ok, "legacy_entries=%d n=%d/%d" % (len(entries), len(rm.symbols), len(direct.symbols))


def c8_parser_version_invalidation():
    root = Path(tempfile.mkdtemp(prefix="rmp_"))
    _repo(root)
    base = AstRepoMapBuilder()
    v1 = _VersionedBuilder(base, "Alpha", "probe-builder-v1")
    cache = RepoMapCache()
    cache.refresh(root, builder=v1)
    v2 = _VersionedBuilder(base, "Beta", "probe-builder-v2")
    rm = cache.refresh(root, builder=v2)
    names = set(_names(rm.symbols))
    ok = names == {"Beta"} and v2.calls >= 1
    return ok, "names=%s calls=%d" % (",".join(sorted(names)), v2.calls)


def c9_changes_and_deletions():
    root = Path(tempfile.mkdtemp(prefix="rmp_"))
    _repo(root)
    b = AstRepoMapBuilder()
    cache = RepoMapCache()
    cache.refresh(root, builder=b)
    (root / "pkg" / "sub.py").write_text("def updated_sub():\n    return 2\n", encoding="utf-8")
    (root / "pkg" / "deep" / "leaf.py").unlink()
    rm = cache.refresh(root, builder=b)
    direct = b.parse(root)
    names = set(_names(rm.symbols))
    ok = (_sig(rm.symbols) == _sig(direct.symbols) and "updated_sub" in names
          and "leaf_fn" not in names)
    return ok, "n=%d/%d names=%s" % (
        len(rm.symbols), len(direct.symbols), ",".join(sorted(names)))


def c10_parse_only_builder():
    root = Path(tempfile.mkdtemp(prefix="rmp_"))
    _repo(root)
    base = AstRepoMapBuilder()
    p = _ParseOnlyBuilder(base)
    rm = RepoMapCache().refresh(root, builder=p)
    direct = base.parse(root)
    ok = len(rm.symbols) > 0 and _sig(rm.symbols) == _sig(direct.symbols) and p.calls >= 1
    return ok, "n=%d/%d calls=%d" % (len(rm.symbols), len(direct.symbols), p.calls)


CHECKS = [
    ("c1", "The code under test is the installed openminion package, not a source checkout (version and site-packages identity recorded).",
     c1_identity, False),
    ("c2", "RepoMapCache.refresh returns symbols for Python files in nested subdirectories (pkg/sub.py, pkg/deep/leaf.py).",
     c2_nested_symbols, True),
    ("c3", "RepoMapCache.refresh(root) yields exactly the same symbols as a direct builder.parse(root).",
     c3_refresh_matches_direct, True),
    ("c4", "Symbols returned by the cached refresh carry root-relative paths down to the subroot (pkg/deep/leaf.py).",
     c4_root_to_subroot_paths, True),
    ("c5", "After save_to()/load_from(), refreshing an unchanged tree still returns the full symbol set.",
     c5_save_load_refresh, True),
    ("c6", "build_repo_map_section with a cache produces the same section string as the direct cache-less build.",
     c6_section_equality, True),
    ("c7", "A legacy cache file with entries but no cached symbols is invalidated instead of yielding empty symbols.",
     c7_legacy_cache_invalidation, True),
    ("c8", "The cache is invalidated when the builder's parser_version changes, so the new builder's symbols are used.",
     c8_parser_version_invalidation, True),
    ("c9", "After a file change and a file deletion, the refreshed cache matches a fresh direct parse.",
     c9_changes_and_deletions, True),
    ("c10", "A builder exposing only parse() is still supported by the cached refresh path.",
     c10_parse_only_builder, True),
]

for cid, claim, fn, bug in CHECKS:
    try:
        ok, observed = fn()
    except Exception as exc:
        ok, observed = False, "EXC %s: %s" % (type(exc).__name__, exc)
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(ok), "observed": str(observed)[:300],
        "bug_specific": bool(bug), "scope": "here",
    }), flush=True)

print("DONE")
