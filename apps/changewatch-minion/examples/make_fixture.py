#!/usr/bin/env python3
"""Build the demo fixture repository (examples/fixture-shop).

The builder is shared with the test suite (tests/conftest.py) so the demo
and the tests always exercise the exact same history:

- v1..v2: pricing behaviour changes (per-line rounding), no test change
- v2..v3: pricing keeps cents again, and the missing pricing test appears
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests.conftest import build_fixture_repo  # noqa: E402


def main() -> int:
    target = Path(__file__).resolve().parent / "fixture-shop"
    if target.exists():
        print(f"already exists: {target}")
        return 0
    repo = build_fixture_repo(target.parent)
    print(f"built {repo}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
