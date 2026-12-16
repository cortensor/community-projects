"""Golden end-to-end offline pipeline test."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def test_offline_demo_matches_golden_board_byte_for_byte() -> None:
    golden_path = Path(__file__).resolve().parent / "golden" / "board_asof_2026-12-16.json"
    expected = golden_path.read_text(encoding="utf-8").replace("\r\n", "\n")

    proc = subprocess.run(
        [sys.executable, "-m", "promise_ledger", "demo", "--as-of", "2026-12-16", "--json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    actual = proc.stdout.replace("\r\n", "\n")
    assert actual == expected
