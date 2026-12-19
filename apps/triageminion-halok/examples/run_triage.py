"""Run one TriageMinion scan.

Examples:
    python examples/run_triage.py --classifier smoke
    python examples/run_triage.py --classifier sdk --approve-all

The SDK path uses whichever provider profile OpenMinion is configured with.
No proposal reaches the outbox unless an approval flag is supplied here or
``approve`` is run afterwards.
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from triageminion.cli import main  # noqa: E402


if __name__ == "__main__":
    argv = sys.argv[1:]
    if not argv or argv[0] not in {"scan", "rescan", "approve", "reject", "export-memory"}:
        argv = ["scan", *argv]
    raise SystemExit(main(["--root", str(PROJECT_ROOT), *argv]))
