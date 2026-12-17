"""Release Pin Checker: an OpenMinion agent that checks whether a project downloads a GitHub release safely.

Question it answers: "Every place <consumer> downloads the <producer>@<tag> release assets, is the file checked
against a pinned SHA-256, and do the pins match what GitHub reports for the release?"

Run:  python agent.py gonka-ai/wasmvm v2.2.10-gonka.1 gonka-ai/gonka upgrade-v0.2.17
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from openminion import Agent, ProviderError, tool

import pinscan

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "demo" / ".openminion" / "agents.json"
REPORTS = HERE / "reports"
SESSION_SUFFIX = __import__("os").environ.get("PINS_SESSION_SUFFIX", "1")

INSTRUCTIONS = """/no_think
You are a release-integrity reviewer for build pipelines.
Step 1: call check_release_pins once with the four values the user gives. It returns facts: release digests,
which files pin them, and every download line with whether a checksum check follows.
Step 2: call write_report once. The tool writes the verdict, the asset table and the unchecked lines itself from
the scan, so you only pass `fixes`: one short imperative Markdown bullet per entry in `problems` (for example
"Pin the SHA-256 of X in Y" or "Run sha256sum -c after the curl at FILE:LINE"), copying file names, line numbers
and asset names exactly as the scan gives them. If `problems` is empty, pass exactly "- none needed"."""


def problems(scan: dict) -> list[tuple[str, str]]:
    """(key, sentence) for every used asset without a pin and every download without a check."""
    return [(a["name"], f'{a["name"]} is downloaded but its SHA-256 is pinned nowhere') for a in scan["assets"] if a.get("used", True) and not a["pinned_in"]] + [
        (f'{s["path"]}:{s["line"]}', f'{s["path"]}:{s["line"]} downloads without a checksum check') for s in scan["unchecked_sites"]
    ]


@tool(min_scope="READ_ONLY", idempotent=True)
def check_release_pins(producer: str, tag: str, consumer: str, ref: str) -> str:
    """Compare a GitHub release's asset digests with the SHA-256 pins and download sites in a consumer repo at a ref."""
    r = pinscan.scan(producer, tag, consumer, ref)
    r["query"] = {"producer": producer, "tag": tag, "consumer": consumer, "ref": ref}
    (REPORTS / "last_scan.json").write_text(json.dumps(r, indent=2), encoding="utf-8")
    slim = {
        "release": r["release"],
        "files_scanned": r["files_scanned"],
        "assets": [{"name": a["name"], "pinned_in": a["pinned_in"]} for a in r["assets"] if a["used"]],
        "assets_not_used_by_consumer": [a["name"] for a in r["assets"] if not a["used"]],
        "unchecked_sites": [f'{s["path"]}:{s["line"]}  {s["text"][:100]}' for s in r["unchecked_sites"]],
        "checked_sites": len(r["download_sites"]) - len(r["unchecked_sites"]),
        "problems": [text for _, text in problems(r)],
    }
    return json.dumps(slim)


def render(scan: dict, fixes: str) -> str:
    """Facts come from the scan, never from the model."""
    q = scan["query"]
    used = [a for a in scan["assets"] if a.get("used", True)]
    unpinned = [a for a in used if not a["pinned_in"]]
    if not scan["download_sites"]:
        verdict = "NO DOWNLOAD FOUND (inconclusive)"
    else:
        verdict = "PASS" if not unpinned and not scan["unchecked_sites"] else "FAIL"
    lines = [
        f"# Release pin check: {q['consumer']}@{q['ref'][:12]} downloading {q['producer']}@{q['tag']}",
        "",
        f"**Verdict: {verdict}**. {len(scan['assets'])} release assets, {len(used)} used here, {len(used) - len(unpinned)} of them pinned; "
        f"{len(scan['download_sites'])} download sites, {len(scan['unchecked_sites'])} without a checksum check. "
        f"Release immutable: {scan['release']['immutable']}. Files scanned: {scan['files_scanned']}.",
        "",
        "| Asset | SHA-256 (GitHub digest) | Pinned in |",
        "|---|---|---|",
    ]
    for a in scan["assets"]:
        lines.append(f"| `{a['name']}` | `{(a['sha256'] or 'none')[:12]}...` | {', '.join(a['pinned_in']) or ('**not pinned**' if a.get('used', True) else 'not used here')} |")
    lines += ["", "## Download sites without a checksum check", ""]
    lines += [f"- `{s['path']}:{s['line']}`: `{s['text']}`" for s in scan["unchecked_sites"]] or ["- none"]
    if verdict == "PASS":
        fixes = "- none needed"
    # The model's bullets are checked for coverage: a problem it left out is added, marked as such.
    missed = [text for key, text in problems(scan) if key not in fixes]
    fixes = fixes.strip() + "".join(f"\n- {text} (added by the checker: missing from the model's list)" for text in missed)
    lines += ["", "## Suggested fixes (model-written)", "", fixes.strip() or "- none", ""]
    return "\n".join(lines)


@tool(min_scope="READ_ONLY")
def write_report(fixes: str) -> str:
    """Write the report for the last scan to reports/. Pass only the fix bullets; the facts are filled in from the scan."""
    scan = json.loads((REPORTS / "last_scan.json").read_text(encoding="utf-8"))
    q = scan["query"]
    out = REPORTS / f"{q['consumer'].split('/')[-1]}-{q['ref'][:12].replace('/', '_')}.md"
    out.write_text(render(scan, fixes), encoding="utf-8")
    return f"saved {out.relative_to(HERE)}"


def main(argv: list[str]) -> int:
    if len(argv) != 5:
        print(__doc__)
        return 2
    producer, tag, consumer, ref = argv[1:]
    REPORTS.mkdir(exist_ok=True)
    prompt = f"producer={producer} tag={tag} consumer={consumer} ref={ref}. Check the pins, then write the report."
    started = time.time()
    try:
        with Agent(instructions=INSTRUCTIONS, tools=[check_release_pins, write_report], session_id=f"pins-{consumer}-{ref}-{SESSION_SUFFIX}".replace("/", "_"), config_path=str(CONFIG)) as agent:
            result = agent.run(prompt)
            print(result.text)
            print("session:", result.session_id, "| run_state:", result.run_state)
            report = REPORTS / f"{consumer.split('/')[-1]}-{ref[:12].replace('/', '_')}.md"
            if report.exists() and report.stat().st_mtime >= started:
                verdict = next((l for l in report.read_text(encoding="utf-8").splitlines() if l.startswith("**Verdict")), "")
                print(f"report: {report.relative_to(HERE)}\n{verdict}")
            if result.metadata.get("error_code"):
                print("run error:", result.metadata["error_code"], result.metadata.get("error_details", ""))
                if result.metadata["error_code"] == "act_closure_unverified":
                    print("note: the tools finished and the report is on disk; OpenMinion's closure judge failed after them "
                          "(openminion/openminion#1119). Re-run to get a verified turn.")
                return 1
    except ProviderError as exc:
        print(f"provider failed: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
