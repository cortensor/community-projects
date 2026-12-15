"""#564 Migration v14 fails on SQLite < 3.33 (UPDATE ... FROM), blocking first run on Ubuntu 20.04.

Bug signal: a SQLite migration in DEFAULT_MIGRATIONS (v14 add_room_participant_join_seq) uses a
top-level `UPDATE ... FROM`, which SQLite < 3.33 rejects. This machine's SQLite is newer, so the
check inspects the migration SQL instead of executing it on an old SQLite.
Fixed: no SQLite migration statement has a top-level UPDATE ... FROM.
Source: written from issue text.
"""
import re
import sys

from openminion.modules.storage.runtime.migrations import DEFAULT_MIGRATIONS


def top_level(sql: str) -> str:
    """Drop everything inside parentheses, so subquery FROMs do not count."""
    out, depth = [], 0
    for ch in sql:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif depth == 0:
            out.append(ch)
    return "".join(out)


offenders = []
for m in DEFAULT_MIGRATIONS:
    for stmt in m.statements:
        flat = top_level(re.sub(r"--[^\n]*", "", stmt)).upper()
        if re.match(r"\s*UPDATE\b", flat) and re.search(r"\bFROM\b", flat):
            offenders.append(f"v{m.version} {m.name}")

if not any(m.version == 14 for m in DEFAULT_MIGRATIONS):
    print("migration v14 not present on this version")
    sys.exit(2)
if offenders:
    print(f"BUG: SQLite migrations use UPDATE ... FROM: {offenders}")
    sys.exit(1)
print("FIXED: no SQLite migration uses top-level UPDATE ... FROM")
sys.exit(0)
