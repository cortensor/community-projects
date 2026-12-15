"""#825 context: RepoMapCache.refresh drops all subdirectory symbols and returns empty symbols after save_to/load_from.

Bug signal: cache.refresh() omits SubClass from pkg/sub.py, or a reloaded cache's refresh() loses
symbols. Fixed: both refreshes return top_fn and SubClass. Compares symbol names, not paths, so
Windows path separators do not matter.
Source: reporter's snippet adapted.
"""
import pathlib
import sys
import tempfile

from openminion.modules.context.repo_map.cache import RepoMapCache
from openminion.modules.context.repo_map.parser import AstRepoMapBuilder

root = pathlib.Path(tempfile.mkdtemp())
(root / "top.py").write_text("def top_fn():\n    return 1\n", encoding="utf-8")
(root / "pkg").mkdir()
(root / "pkg" / "sub.py").write_text("class SubClass:\n    pass\n", encoding="utf-8")
builder = AstRepoMapBuilder()
want = {"top_fn", "SubClass"}
direct = {s.name for s in builder.parse(root).symbols}
if not want <= direct:
    print(f"direct parse missing symbols: {direct}")
    sys.exit(2)
cache = RepoMapCache()
r1 = {s.name for s in cache.refresh(root, builder=builder).symbols}
cache_file = root.parent / (root.name + "-cache.json")
cache.save_to(cache_file)
r2 = {s.name for s in RepoMapCache.load_from(cache_file).refresh(root, builder=builder).symbols}
if not (want <= r1 and want <= r2):
    print(f"BUG: refresh={sorted(r1)} loaded_refresh={sorted(r2)}")
    sys.exit(1)
print(f"FIXED: refresh={sorted(r1)} loaded_refresh={sorted(r2)}")
sys.exit(0)
