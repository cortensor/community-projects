"""Replace local absolute paths in recorded runs before publishing (OpenMinion puts cwd into its prompt).

    python scripts/redact_runs.py runs
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent


def main() -> int:
    target = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "runs")
    subs = [(str(ROOT), "<repo>"), (json.dumps(str(ROOT))[1:-1], "<repo>"), (os.path.expanduser("~"), "<home>")]
    changed = 0
    for path in target.rglob("*"):
        if path.suffix not in {".jsonl", ".json", ".md", ".log", ".txt"} or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        new = text
        for old, rep in subs:
            new = new.replace(old, rep)
        # truncated copies of the working path (the runtime cuts long cwd strings mid-name)
        new = re.sub(r"<home>/[^\"\\]*?(?=\\n|\\\"|\")", "<repo>", new)
        if new != text:
            path.write_text(new, encoding="utf-8")
            changed += 1
    print(f"redacted {changed} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
