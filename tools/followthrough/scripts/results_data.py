"""Turn one live sweep into the tracked data of the frozen results page (ADR 0030).

    uv run python scripts/results_data.py RUN_DIR SNAPSHOT OUT

RUN_DIR holds the sweep's digest.json and metrics.json; SNAPSHOT is the GitHub snapshot that sweep read (it gives
issue or pull request and the status labels, nothing else is copied). OUT is written as JSON with thread numbers,
kinds, status labels, dates, actions and run counts only: followthrough.results.assert_clean refuses titles, bodies,
user names and quotes. The snapshot must be the one the sweep read: every listed thread has to be in it.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from followthrough import results
from followthrough.config import load


def build(run: Path, snapshot_path: Path) -> dict:
    digest, metrics = (json.loads((run / name).read_text(encoding="utf-8")) for name in ("digest.json", "metrics.json"))
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    if snapshot.get("repo") != digest["repo"]:
        raise ValueError(f"snapshot is of {snapshot.get('repo')}, the sweep read {digest['repo']}")
    doc = results.document(digest, metrics, snapshot, load("policy")["labels"]["status_prefix"])
    missing = [row["number"] for row in doc["items"] if row["kind"] is None]
    if missing:
        raise ValueError(f"{len(missing)} listed threads are not in the snapshot, first #{missing[0]}")
    return doc


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    doc = build(Path(argv[0]), Path(argv[1]))
    out = Path(argv[2])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{out}: {len(doc['items'])} lines, {doc['threads']} threads, as of {doc['as_of']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
