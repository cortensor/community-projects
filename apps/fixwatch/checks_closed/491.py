"""#491 git.status misparses porcelain v2 rename records (path includes rename score and old path).

Bug signal: parse_status_porcelain_v2 returns "R100 new_name.txt\told_name.txt" (or similar) as the
path of a `2 R.` rename record / `2 C.` copy record.
Fixed: rename and copy records yield the destination path only ("new_name.txt", "copied.py",
"new dir/my file.txt"); ordinary and untracked control rows still parse.
Fix PR: #513 (merged to dev 2026-11-03).
Source: written from fix PR 513 tests.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

from openminion.tools.git.parsers import parse_status_porcelain_v2

stdout = (
    "# branch.head main\n"
    "1 .M N... 100644 100644 100644 abc def README.md\n"
    "2 R. N... 100644 100644 100644 abc def R100 new_name.txt\told_name.txt\n"
    "2 C. N... 100644 100644 100644 abc def C75 copied.py\tsrc.py\n"
    "2 R. N... 100644 100644 100644 abc def R90 new dir/my file.txt\told.txt\n"
    "? notes.txt\n"
)
paths = sorted(e.path for e in parse_status_porcelain_v2(stdout).files)
want = sorted(["README.md", "new_name.txt", "copied.py", "new dir/my file.txt", "notes.txt"])
if "README.md" not in paths or "notes.txt" not in paths:
    print(f"control failed: ordinary/untracked rows not parsed: {paths!r}")
    sys.exit(3)
if paths != want:
    print(f"BUG: rename/copy paths misparsed: {paths!r}")
    sys.exit(1)
print(f"FIXED: rename/copy destination paths {paths!r}")
sys.exit(0)
