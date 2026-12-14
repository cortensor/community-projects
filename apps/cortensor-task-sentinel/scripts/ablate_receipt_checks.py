"""Ablation of the receipt checks: switch off one check at a time and see which tests catch it.

For each check, this copies the repository into a temporary folder, makes one exact text edit in
src/cortensor_validator/receipts.py that disables the check, runs the receipt, verify, quorum and
batch tests against that copy, and records the tests that fail. A check whose removal fails no test
would be untested, so every row should name at least one failing test.

Run: uv run python scripts/ablate_receipt_checks.py
Writes docs/receipt_ablation.json and prints a table. No network and no model.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = "src/cortensor_validator/receipts.py"
SELECT = "receipt or quorum or verify or batch or keygen"
# Everything the ablation copies or runs. docs/receipt_ablation.json records their hashes, and a test
# fails when one changes, so the table is rerun only when its result could change.
INPUT_DIRS = ("src", "tests", "examples")
INPUT_FILES = (
    "pyproject.toml",
    "docs/verify.js",
    "docs/verify.html",
    "scripts/ablate_receipt_checks.py",
)


def input_hashes(root: Path = ROOT) -> dict[str, str]:
    paths = [root / f for f in INPUT_FILES]
    for part in INPUT_DIRS:
        paths += [
            p
            for p in (root / part).rglob("*")
            if p.is_file() and "__pycache__" not in p.parts
        ]
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(paths)
    }


# (check, what it stops, exact text, replacement). Each text must occur exactly once.
ABLATIONS = [
    (
        "trusted key list",
        "a receipt signed by any key, including the attacker's own",
        "    if not isinstance(pub, str) or pub.lower() not in trusted:\n        return False",
        "    if not isinstance(pub, str):\n        return False",
    ),
    (
        "ed25519 signature",
        "an edited receipt or one signed by a different private key",
        "Ed25519PublicKey.from_public_bytes(bytes.fromhex(pub)).verify(",
        "(lambda *args: None)(",
    ),
    (
        "known outcome",
        "a signed receipt whose outcome is not CERTIFIED or REJECTED",
        'receipt["outcome"] not in OUTCOMES or ',
        "",
    ),
    (
        "drop a key that signed both outcomes",
        "a validator voting on both sides of the same task and code",
        'both = by_outcome["CERTIFIED"] & by_outcome["REJECTED"]',
        "both = set()",
    ),
    (
        "one vote per public key",
        "one key voting twice under two validator ids",
        '.add(receipt["public_key"].lower())',
        '.add(receipt["validator_id"])',
    ),
    (
        "group by code hash",
        "votes for different programs counted as one task",
        'votes[(receipt["task_id"], receipt["code_hash"])]',
        'votes[(receipt["task_id"], "")]',
    ),
    (
        "strict majority",
        "an ACCEPT when certify and reject votes tie",
        "if yes >= minimum and yes > no:",
        "if yes >= minimum:",
    ),
    (
        "verify fails on an empty file",
        "an empty receipts file passing verify",
        '    if not receipts:\n        print("no receipts found, nothing verified")\n        return 1\n',
        "",
    ),
    (
        "quorum fails with no valid receipt",
        "a file of forgeries passing quorum",
        '    if not rows:\n        print("no valid receipts, no decision")\n        return 1\n',
        "",
    ),
]


def failing_tests(copy: Path) -> list[str]:
    run = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            "-k",
            SELECT,
            "-rf",
            "tests",
        ],
        cwd=copy,
        capture_output=True,
        text=True,
        check=False,
    )
    return sorted(
        set(re.findall(r"^FAILED tests/\S+::(\w+)", run.stdout, flags=re.MULTILINE))
    )


def main() -> int:
    source = (ROOT / TARGET).read_text(encoding="utf-8")
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "repo"
        for part in INPUT_DIRS:
            shutil.copytree(
                ROOT / part, copy / part, ignore=shutil.ignore_patterns("__pycache__")
            )
        (copy / "docs").mkdir()
        for name in INPUT_FILES[:3]:
            shutil.copy2(ROOT / name, copy / name)
        baseline = failing_tests(copy)
        if baseline:
            print(f"baseline already fails: {baseline}")
            return 1
        for check, stops, old, new in ABLATIONS:
            assert source.count(old) == 1, (
                f"ablation text for {check!r} must occur exactly once"
            )
            (copy / TARGET).write_text(source.replace(old, new), encoding="utf-8")
            failed = failing_tests(copy)
            rows.append(
                {
                    "check_removed": check,
                    "what_gets_through": stops,
                    "tests_that_fail": failed,
                }
            )
            print(f"{check:40} {len(failed):2} failing  {', '.join(failed) or 'NONE'}")
        (copy / TARGET).write_text(source, encoding="utf-8")
    out = {
        "selection": SELECT,
        "baseline_failures": 0,
        "rows": rows,
        "inputs": input_hashes(),
    }
    (ROOT / "docs" / "receipt_ablation.json").write_text(
        json.dumps(out, indent=2) + "\n", encoding="utf-8"
    )
    return 0 if all(r["tests_that_fail"] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
