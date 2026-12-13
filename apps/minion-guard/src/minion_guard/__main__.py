"""Entrypoint for ``python -m minion_guard``."""

from __future__ import annotations

import sys

from minion_guard.cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
