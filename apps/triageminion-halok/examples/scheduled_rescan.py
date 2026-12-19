"""Scheduled re-scan entry point.

Run this from cron, a systemd timer, or OpenMinion's task tooling.  It only
stages new proposals in ``data/pending``; it can never approve a write.
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from triageminion.cli import main  # noqa: E402


if __name__ == "__main__":
    args = sys.argv[1:] or ["--classifier", "sdk"]
    raise SystemExit(main(["--root", str(PROJECT_ROOT), "rescan", *args]))
