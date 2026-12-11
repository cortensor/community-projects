"""Subprocess entry point: python -m hallmarked.probes.runner SPEC_FILE (see probes.base)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from hallmarked.probes.base import run_in_child


def main(argv: list[str]) -> int:
    run_in_child(json.loads(Path(argv[0]).read_text(encoding="utf-8")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
