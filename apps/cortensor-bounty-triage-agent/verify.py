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
        sys.exit(
            f"FAIL | Cannot read requirements.txt. Restore the project files. {exc}"
        )

try:
    from agent import competition_rules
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


def check_decisions(rows, overlap):
    """Change one input at a time in local policy, without fabricating model replies."""
    matched = [
        row
        for row in rows
        if (row["repo"], row["number"]) == ("openminion/openminion", 1236)
    ]
    if len(matched) != 1 or len(matched[0]["history"]) != 1:
        raise ValueError("Expected both #1236 ownership snapshots")
    current = matched[0]
    first = current["history"][0]
    if (
        first["owners"]
        or not current["owners"]
        or (first["verdict"], current["verdict"]) != ("GO", "NEEDS_INFO")
    ):
        raise ValueError("Unexpected #1236 ownership transition")
    inputs = current["state"], current["comments"], current["signals"]
    unassigned = competition_rules(*inputs, assigned=False)[1]
    assigned = competition_rules(*inputs, assigned=True)[1]
    if (unassigned, assigned) != ("GO", "NEEDS_INFO"):
        raise ValueError(
            "The #1236 assignment control no longer changes the rule verdict"
        )

    if len(overlap) != 1:
        raise ValueError("Expected one #418 overlap snapshot")
    record = overlap[0]
    baseline = rank([{k: v for k, v in record.items() if k != "timeline"}])[0]
    checked = rank(overlap)[0]
    if (
        (checked["repo"], checked["number"]) != ("Feel-ix-343/markdown-oxide", 418)
        or checked.get("timeline", {}).get("references")
        != [{"number": 609, "state": "open"}]
        or (baseline["action"], checked["action"]) != ("Investigate", "Coordinate")
        or baseline["verdict"] != "GO"
        or checked["verdict"] != "GO"
    ):
        raise ValueError(
            "Expected open PR #609 to change the action for #418 while preserving GO"
        )
    print(
        f"Rule control | #1236 at {current['comments']} comments and {current['signals']} signals | unassigned {unassigned} | assigned {assigned}"
    )
    print(
        f"Routing control | #418 model GO | without timeline {baseline['action']} | with open PR #609 {checked['action']}"
    )


def check_assignment_pairs(rows):
    """Replay real pairs with unchanged discussion counts and check local routing."""
    pairs = {
        row["number"]: row
        for row in rows
        if row["repo"] == "openminion/openminion" and row["number"] in (1268, 1269, 1270)
    }
    if set(pairs) != {1268, 1269, 1270}:
        raise ValueError("Missing assignment comparison")
    for n, after in sorted(pairs.items()):
        if len(after["history"]) != 1:
            raise ValueError(f"Expected two captures for #{n}")
        before = after["history"][0]
        if (
            before["title"] != after["title"]
            or before["owners"]
            or after["owners"] != ["wireindevice"]
            or any(
                (r["state"], r["comments"], r["signals"]) != ("open", 0, 0)
                for r in (before, after)
            )
            or (before["verdict"], after["verdict"]) != ("GO", "NEEDS_INFO")
            or (before["action"], after["action"]) != ("Investigate", "Coordinate")
        ):
            raise ValueError(f"Assignment comparison changed for #{n}")
    print("Assignment pairs | #1268, #1269, #1270 | 0 comments and signals | owners 0 -> 1")


def check_suggestions(baselines, samples):
    """Keep prompt comparisons separate from changes in issue ownership."""
    old = {d["issue"]["issue_number"]: d for d in baselines}
    fresh = {d["issue"]["issue_number"]: d for d in samples}
    if len(samples) != 4 or set(fresh) != {1262, 1268, 1269, 1270}:
        raise ValueError("Missing or repeated suggestion record")
    rank(samples)
    for number, sample in sorted(fresh.items()):
        if sample["issue"]["repo"] != "openminion/openminion":
            raise ValueError(f"Unexpected suggestion repository for #{number}")
        print(f"Suggestion #{number} | {sample['report']['verdict']}")
        if number != 1262:
            original = old[number]
            if original["issue"] != sample["issue"] or any(
                original["runtime"][k] != sample["runtime"][k] for k in ("sdk", "model")
            ):
                raise ValueError(f"Comparison inputs changed for #{number}")
            print("  Earlier |", original["report"]["summary"])
        print("  Revised |", sample["report"]["summary"])
    print("Suggestion text needs review. See #1269 in examples/pr-review-checks.txt.")


def main() -> None:
    print(
        f"Offline evidence check | {platform.system()} | Python {platform.python_version()}"
    )
    captures = demo()
    rows = rank(captures)
    overlap = load_records(ROOT / "overlap")
    additional = rank(overlap)
    suggestions = load_records(ROOT / "suggestions")
    scope = load_records(ROOT / "scope")
    cases = {row["number"]: row for row in rank(scope)}
    if (
        len(scope) != 2 or set(cases) != {1275, 1279}
        or any(row["repo"] != "openminion/openminion" or row["action"] != "Coordinate"
               or row["verdict"] != "NEEDS_INFO" for row in cases.values())
        or "Feature request" not in cases[1279]["reason"]
        or cases[1275]["timeline"]["references"] != [{"number": 1282, "state": "open"}]
        or not any(link["url"].endswith("#issuecomment-7834072462")
                   for link in cases[1275]["discussion"])
    ):
        raise ValueError("Unexpected scope evidence for #1275 or #1279")
    all_records = captures + overlap + suggestions + scope
    ids = [d["runtime"]["turns"][-1]["run_id"] for d in all_records]
    if len(ids) != len(set(ids)):
        raise ValueError("Repeated final run ID across model captures")
    print(
        f"Replay | {len(ids)} distinct final runs | {len(rank(all_records))} issues"
    )
    for row in rows + additional:
        trail = " -> ".join(item["verdict"] for item in row["history"] + [row])
        print(
            f"  {row['repo']} #{row['number']} | model {trail} | action {row['action']}"
        )
    for number, row in sorted(cases.items()):
        print(f"Scope #{number} | {row['action']} | {row['reason']}")
        print("  Model suggestion |", row["summary"])
    check_decisions(rows, overlap)
    check_assignment_pairs(rows)
    check_suggestions(load_records(ROOT / "assigned"), suggestions)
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
