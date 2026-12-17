"""Give the specialist an exam. Usage: python evals/run.py CONFIG MODEL_NAME OUT.jsonl"""

import json
import sys
import tempfile
import time
from pathlib import Path

from cases import CASES

from check_audit.models import Finding
from check_audit.specialist import review

config, name, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
done = {json.loads(l)["case"] for l in out.read_text().splitlines()} if out.exists() else set()
for level, title, answer, (tool, rule, message), file, mark, files in CASES:
    if title in done:
        continue
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for path, text in files.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(text)
        line = next(n for n, l in enumerate(files[file].splitlines(), 1) if mark in l)
        finding = Finding(id="1", tool=tool, rule=rule, title=message, file=file, line=line, tool_severity="high")
        started = time.time()
        got = review(finding, root, set(), config_path=config, model_name=name)
    row = {"level": level, "case": title, "answer": answer, "got": got.verdict, "by": got.reviewed_by,
           "seconds": round(time.time() - started), "reason": got.reason}
    with out.open("a") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
