"""#492 file.find and file.search glob patterns match across path separators (over-matching).

Bug signal: LocalStorageBackend.find(pattern='src/*.py') / search(file_glob='src/*.py') also return
src/deeper/b.py. Fixed: only src/a.py is matched by both.
Source: written from issue text.
"""
import os
import sys
import traceback


def _crash(t, v, tb):  # crash = could not run (exit 3), never a false BUG
    traceback.print_exception(t, v, tb)
    sys.stdout.flush()
    sys.stderr.flush()
    import os as _os
    _os._exit(3)


sys.excepthook = _crash
from pathlib import Path

from openminion.tools.file.backends.local import LocalStorageBackend

root = Path(os.getcwd()) / "ws"
(root / "src" / "deeper").mkdir(parents=True)
(root / "src" / "a.py").write_text("needle\n")
(root / "src" / "deeper" / "b.py").write_text("needle\n")

backend = LocalStorageBackend(root)
found = sorted(Path(m.path).name for m in backend.find(str(root), pattern="src/*.py").matches)
res = backend.search(str(root), query="needle", file_glob="src/*.py")
searched = sorted({Path(getattr(m, "path", getattr(m, "file", ""))).name for m in res.matches})

if "b.py" in found or "b.py" in searched:
    print(f"BUG: find={found} search={searched}")
    sys.exit(1)
if found == ["a.py"] and searched == ["a.py"]:
    print(f"FIXED: find={found} search={searched}")
    sys.exit(0)
print(f"unexpected: find={found} search={searched}")
sys.exit(2)
