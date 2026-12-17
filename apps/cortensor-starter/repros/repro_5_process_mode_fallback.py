"""Repro 5: an unknown runtime.process_mode value silently runs as "daemon".

The accepted spellings are single-process, single_process, inproc and in-process.
Anything else, including the natural `in_process`, becomes "daemon" without a warning,
and the daemon route is where #603's session-ownership errors come from.

Run: uv run python repros/repro_5_process_mode_fallback.py   (no network)
Exit code 0 means it reproduced.
"""

from __future__ import annotations

import sys

from openminion.base.config.parse import _normalize_process_mode


def main() -> int:
    values = ["single-process", "single_process", "in-process", "in_process", "inprocess", "single", "local", "sigle-process"]
    results = {value: _normalize_process_mode(value) for value in values}
    for value, mode in results.items():
        print(f"{value!r:18} -> {mode}")
    reproduced = results["in_process"] == "daemon" and results["sigle-process"] == "daemon"
    print("RESULT:", "reproduced" if reproduced else "not reproduced")
    return 0 if reproduced else 1


if __name__ == "__main__":
    sys.exit(main())
