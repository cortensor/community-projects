"""Print the marks of each exam file."""

import json
import sys

for path in sys.argv[1:]:
    rows = [json.loads(l) for l in open(path)]
    print(f"\n{path}: {len(rows)} cases")
    for level in (1, 2, 3, 4):
        mine = [r for r in rows if r["level"] == level]
        if not mine:
            continue
        right = sum(r["got"] == r["answer"] for r in mine)
        silent = sum(r["by"] == "nobody" for r in mine)
        missed = [r["case"] for r in mine if r["answer"] == "real" and r["got"] == "false_alarm"]
        print(f"  level {level}: {right}/{len(mine)} right, {silent} without an answer" + (f", DANGEROUS MISS: {missed}" if missed else ""))
    for r in rows:
        if r["got"] != r["answer"]:
            print(f"    - {r['case']}: should be {r['answer']}, said {r['got']}. {r['reason'][:170]}")
