"""Module entry point for `python -m promise_ledger`."""

from __future__ import annotations

import sys

from promise_ledger.cli import main

if __name__ == "__main__":
    sys.exit(main())
