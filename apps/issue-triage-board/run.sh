#!/usr/bin/env bash
set -e
echo "[*] Running issue-triage-board tests..."
pytest -v
echo "[*] Running dry-run example triage..."
python3 triage_board.py --fixture examples/issues.json --dry-run
echo "[*] All checks completed successfully."
