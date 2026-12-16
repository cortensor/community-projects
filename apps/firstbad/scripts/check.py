"""Run every check before a commit: lint, then tests."""

import subprocess
import sys

STEPS = [
    [sys.executable, "-m", "ruff", "check", "src", "tests", "scripts"],
    [sys.executable, "-m", "pytest", "-q"],
]

for step in STEPS:
    print("$", " ".join(step[2:]), flush=True)
    if subprocess.run(step).returncode != 0:
        sys.exit(1)
print("all checks passed")
