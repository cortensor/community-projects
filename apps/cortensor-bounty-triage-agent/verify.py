"""Verify the bundled evidence offline. Run after installing requirements.txt."""

from __future__ import annotations

import difflib
import platform
import re
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

INSTALL = "Run python -m pip install -r requirements.txt in the project environment."


def check_environment():
    pins = Path(__file__).with_name("requirements.txt").read_text(encoding="utf8")
    for package, expected in re.findall(r"^([\w.-]+)==(\S+)", pins, re.MULTILINE):
        try:
            actual = version(package)
        except PackageNotFoundError:
            sys.exit(f"FAIL | Missing {package}. {INSTALL}")
        if actual != expected:
            sys.exit(f"FAIL | Found {package} {actual}, expected {expected}. {INSTALL}")


# Diagnose missing packages before importing the SDK-dependent workflow.
if __name__ == "__main__":
    try:
        check_environment()
    except OSError as exc:
        sys.exit(f"FAIL | Cannot read requirements.txt. Restore the project files. {exc}")

try:
    from queue_view import render_queue
    from review import render_review
    from triage_queue import ROOT, demo, load_records, rank
except ImportError as exc:
    if __name__ != "__main__":
        raise
    sys.exit(f"FAIL | {exc}. {INSTALL}")

SKIP = "#1240 SKIP requires Windows with China Standard Time"
ZONE_HEADER = "09:30 China Standard Time, UTC instants"


def compare(name: str, expected: list[str], actual: list[str]) -> None:
    if expected != actual:
        diff = difflib.unified_diff(
            expected,
            actual,
            fromfile=f"recorded/{name}",
            tofile=f"current/{name}",
            lineterm="",
        )
        raise ValueError("\n".join(diff))


def check_output(name: str, output: str) -> set[int]:
    """Allow only the environment header and the documented timezone skip to vary."""
    expected = (ROOT / name).read_text(encoding="utf8").splitlines()
    current = output.splitlines()
    if name == "sdk-checks.txt":
        if (
            not current
            or current[0] != f"{platform.system()} {platform.python_version()}"
        ):
            raise ValueError("Missing or inconsistent Python environment header")
        expected[0] = current[0]
        if SKIP in current:
            start = expected.index(ZONE_HEADER)
            if not expected[start + 1].startswith("#1240 DIFF "):
                raise ValueError("Unexpected timezone reference")
            expected[start : start + 2] = [SKIP]
    compare(name, expected, current)
    return {
        int(match[1])
        for line in current
        if line != SKIP and (match := re.match(r"^#(\d+) ", line))
    }


def reproduce(script: str, name: str) -> set[int]:
    result = subprocess.run(
        [sys.executable, "-X", "utf8", script],
        cwd=ROOT.parent,
        stdout=subprocess.PIPE,
        encoding="utf8",
        timeout=120,
        check=True,
    )
    return check_output(name, result.stdout)


def main() -> None:
    print(
        f"Offline evidence check | {platform.system()} | Python {platform.python_version()}"
    )
    captures = demo()
    rows = rank(captures)
    overlap = load_records(ROOT / "overlap")
    additional = rank(overlap)
    if len(additional) != 1 or (
        additional[0]["repo"],
        additional[0]["number"],
        additional[0]["verdict"],
        additional[0]["action"],
    ) != ("Feel-ix-343/markdown-oxide", 418, "GO", "Coordinate"):
        raise ValueError(
            "The #418 overlap example no longer demonstrates the recorded action"
        )
    all_records = captures + overlap
    ids = [d["runtime"]["turns"][-1]["run_id"] for d in all_records]
    if len(ids) != len(set(ids)):
        raise ValueError("Repeated final run ID across model captures")
    print(
        f"Replay | {len(ids)} distinct final runs | {len(rows) + len(additional)} issues"
    )
    for row in rows + additional:
        trail = " -> ".join(item["verdict"] for item in row["history"] + [row])
        print(
            f"  {row['repo']} #{row['number']} | model {trail} | action {row['action']}"
        )
    for name, generated in [
        ("queue.html", render_queue(rows)),
        ("review.html", render_review()),
    ]:
        compare(
            name,
            (ROOT / name).read_text(encoding="utf8").splitlines(),
            generated.splitlines(),
        )
    print("Pages | queue.html and review.html match the captures")
    reports = reproduce("repro_sdk_matrix.py", "sdk-checks.txt")
    reports.update(reproduce("repro_pr_review.py", "pr-review-checks.txt"))
    required = {1218, *range(1233, 1240), *range(1260, 1271)}
    if not required.issubset(reports):
        raise ValueError(f"Missing SDK reports {sorted(required - reports)}")
    if 1240 not in reports:
        print(SKIP)
    print(
        f"SDK | {len(reports)} of {len(required) + 1} reports reproduced the recorded behavior"
    )
    print("PASS | Consistency checked. No live inference or endpoint authentication.")


if __name__ == "__main__":
    try:
        main()
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        subprocess.SubprocessError,
    ) as exc:
        sys.exit(f"FAIL | {exc}")
