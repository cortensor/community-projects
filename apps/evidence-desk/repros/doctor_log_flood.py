#!/usr/bin/env python3
"""openminion doctor floods INFO bootstrap logs before its report.

Echo config, no API key needed. Creates a throwaway config in a temp
dir, runs `openminion doctor`, and counts INFO log lines on stderr vs
diagnostic lines on stdout. In a terminal both streams interleave, so
the report is buried under tool-registrar bootstrap lines.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

cli = Path(sys.executable).parent / "openminion"
if not cli.exists():
    raise SystemExit(f"openminion CLI not found next to {sys.executable}")

with tempfile.TemporaryDirectory() as tmp:
    config_dir = Path(tmp) / ".openminion"
    config_dir.mkdir()
    (config_dir / "agents.json").write_text(json.dumps({
        "default_agent": "default",
        "agents": {"default": {"name": "default", "provider": "echo"}},
        "storage": {"backend": "sqlite", "path": str(Path(tmp) / "state.db")},
    }))
    proc = subprocess.run(
        [str(cli), "doctor"], cwd=tmp, capture_output=True, text=True,
        timeout=120,
    )

info_lines = [ln for ln in proc.stderr.splitlines() if " INFO " in ln]
report_lines = proc.stdout.splitlines()
print("exit code:", proc.returncode)
print("stdout diagnostic lines:", len(report_lines))
print("stderr INFO bootstrap lines:", len(info_lines))
print("first INFO line:", info_lines[0] if info_lines else None)
print("first report line:", report_lines[0] if report_lines else None)
print("EXPECTED: doctor prints its diagnostic report (logs at WARNING+ "
      "by default, or INFO behind a --verbose flag)")
print("OBSERVED on 0.1.25: dozens of INFO tool-registrar bootstrap lines "
      "on stderr accompany a much shorter report on stdout")
