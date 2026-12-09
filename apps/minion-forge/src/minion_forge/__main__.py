"""Module entrypoint for `python -m minion_forge`."""

from __future__ import annotations

import sys

from minion_forge.cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
