"""Build the root-level live evidence page from the recorded run."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from two_b_sieve.render import render_html  # noqa: E402


def main() -> int:
    run_path = ROOT / "demo" / "evidence" / "run.json"
    report = json.loads(run_path.read_text(encoding="utf-8"))
    (ROOT / "index.html").write_text(
        render_html(report, asset_prefix=""),
        encoding="utf-8",
    )
    print(f"wrote {ROOT / 'index.html'} from {run_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
