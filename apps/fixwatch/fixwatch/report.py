"""REPORT.md / REPORT_GOLDEN.md from results/."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

from .matrix import check_sha
from .verdict import vkey

ROOT = Path(__file__).resolve().parent.parent
SYMBOL = {"FIXED": "ok", "BUG": "BUG", "FLAKY": "~", "ERROR": "err"}
SHIPPED = ("FIXED", "REGRESSED_THEN_FIXED")  # fixed in a released wheel (not ..._REGRESSED_ON_DEV)


def load_current(source: str) -> tuple[list[dict], int]:
    """Stored results whose check script is unchanged, and how many were dropped because it changed."""
    recs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "results" / source).glob("*.json"))]
    recs.sort(key=lambda r: r["issue"])
    folder = ROOT / {"agent": "checks/agent", "blocks": "probes"}.get(source, "checks")

    def current(r: dict) -> bool:  # a result whose check was deleted or rewritten no longer stands for the issue
        s = folder / f"{r['issue']}.py"
        return s.exists() and r.get("check_sha") in (check_sha(s), hashlib.sha256(s.read_bytes()).hexdigest()[:16])
    kept = [r for r in recs if current(r)]
    return kept, len(recs) - len(kept)


def thread_cell(ev: dict | None) -> str:
    """'Verified in thread' cell: published versions with a link, or why the label is held, or blank."""
    ev = ev or {}
    parts = []
    if pv := ev.get("published_verification"):
        parts.append(f"[{', '.join(pv.get('versions') or [])}]({pv.get('url', '')})" + (f" by {pv['by']}" if pv.get("by") else ""))
    if held := ev.get("held"):
        parts.append(f"held: {held.get('reason', '')}" + (f" ([link]({held['url']}))" if held.get("url") else ""))
    return "; ".join(parts).replace("|", "/").replace("\n", " ")


def load_wheels() -> dict:
    p = ROOT / "data" / "wheels.json"  # written by `fixwatch wheels`
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def wheels_section(versions: list[str], wheels: dict) -> list[str]:
    """Wheel filename and SHA256 for each tested release, short in the table, full in a sha256sum-style block."""
    rows = [(v, wheels[v]) for v in versions if wheels.get(v)]
    if not rows:
        return []
    return ["", "## Wheels tested", "", "The `py3-none-any` wheel PyPI serves for each release in the matrix "
            "(`data/wheels.json`, from `fixwatch wheels`).", "",
            "| Version | Wheel | SHA256 | Uploaded (UTC) |", "|---|---|---|---|"] + [
        f"| {v} | {w['filename']} | `{w['sha256'][:12]}` | {(w.get('upload_time') or '')[:16].replace('T', ' ')} |"
        for v, w in rows] + ["", "<details><summary>Full SHA256 (sha256sum format)</summary>", "", "```"] + [
        f"{w['sha256']}  {w['filename']}" for _, w in rows] + ["```", "", "</details>"]


def wheel_hashes(r: dict, version: str, wheels: dict) -> str:
    """PyPI metadata hash and the hash of the wheel the runs installed, labelled, and whether they match."""
    pypi = (wheels.get(version) or {}).get("sha256")
    got = {x.get("installed_sha256") for x in r["runs"].get(version) or []}
    out = [f"PyPI `{pypi[:12]}`"] if pypi else []
    seen = got - {None}
    if not seen:
        out.append("installed: not recorded")
    elif seen == {pypi}:
        out.append("installed: match" if None not in got else "installed: match (some runs not recorded)")
    elif not pypi:
        out.append("installed " + ", ".join(f"`{h[:12]}`" for h in sorted(seen)) + " (no PyPI hash to compare)")
    else:  # a recorded hash that differs from PyPI
        out.append("installed: **MISMATCH** " + ", ".join(f"`{h[:12]}`" if h else "not recorded" for h in sorted(got, key=str)))
    return ", ".join(out) if pypi or got - {None} else ""


def acceptance(issues: dict[int, dict], fixes: dict[str, dict], source: str = "golden",
               accepted: dict | None = None, thread: dict | None = None, wheels: dict | None = None) -> str:
    """ACCEPTANCE.md: one row per FIXED issue, grouped by the first wheel that shows the fix."""
    def load(name: str) -> dict:
        p = ROOT / "data" / name
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    accepted = load("accepted_fixes.json") if accepted is None else accepted
    thread = load("thread_evidence.json") if thread is None else thread  # optional, written from the issue threads
    wheels = load_wheels() if wheels is None else wheels
    newest = max(json.loads((ROOT / "releases.json").read_text()), key=vkey)
    recs = [r for r in load_current(source)[0]  # open issues and complete rows only, as in build()
            if r["issue"] in issues and r["verdict"]["verdict"] in SHIPPED and {newest, "dev"} <= r["outcome"].keys()]
    by_wheel: dict[str, list[dict]] = {}
    for r in recs:
        by_wheel.setdefault(r["verdict"]["first_fixed_in"], []).append(r)
    lines = ["# Shipped-fix evidence", "",
             "Each check tests the accepted fix's code path, not the maintainer's full acceptance checklist "
             "(see the notes in [checks/GOLDEN_NOTES.md](checks/GOLDEN_NOTES.md) for what each one does not cover).", "",
             f"{len(recs)} open `status:awaiting-release` issues whose accepted fix already shows in a released wheel. "
             "For each: the accepted fix (`data/accepted_fixes.json`), the first wheel where the check gives "
             "FIXED, the releases where the same check gives BUG (the negative control)"
             + (", any published-package verification already posted in the issue thread or the reason the label is held "
                "(`data/thread_evidence.json`)" if thread else "")
             + ", and the other merged PRs that mention the issue (`data/fixes.json`, mostly unrelated). "
             + ("The first-wheel cell shows the start of two SHA256s: `PyPI`, from PyPI's metadata (`data/wheels.json`, full hashes "
                "in REPORT_GOLDEN.md, Wheels tested), and `installed`, of the wheel file each run's venv was installed from, "
                "downloaded and checked against the PyPI hash before install (`installed_sha256` in each run; "
                "`not recorded` for runs stored before that check). "
                if wheels else "")
             + f"Generated by `fixwatch report --source {source}` from `results/{source}/`.", "",
             "This evidence was posted upstream as one consolidated note, "
             "[openminion/openminion#1217](https://github.com/openminion/openminion/issues/1217)."]
    if thread:
        shown = [thread.get(str(r["issue"])) or {} for r in recs]
        verified = sum(bool(e.get("published_verification")) for e in shown)
        held = sum(bool(e.get("held")) for e in shown)
        neither = sum(not e.get("published_verification") and not e.get("held") for e in shown)
        lines += ["", f"For {neither} of the {len(recs)}, no published-package verification of the accepted fix is in the "
                  f"thread yet and the label is not held for another reason. {verified} already have one, and {held} are held "
                  "(some issues are both)."]
    extra = " Verified in thread |" if thread else ""
    for wheel in sorted(by_wheel, key=lambda v: vkey(v.lstrip("<>=").split(",")[-1].lstrip("<>="))):
        rows = by_wheel[wheel]
        lines += ["", f"## First shipped in {wheel} ({len(rows)})", "",
                  f"| Issue | Accepted fix | First wheel | BUG on (control) |{extra} Other PRs mentioning it | Evidence |",
                  "|---|---|---|---|" + ("---|" if thread else "") + "---|---|"]
        for r in rows:
            n = r["issue"]
            title = issues.get(n, {}).get("title", "")[:60].replace("|", "/")
            fix = accepted.get(str(n), [])
            fix_cell = " + ".join(f"#{p}" for p in fix) or "not recorded"
            other = ", ".join(f"#{p['number']}" for p in fixes.get(str(n), {}).get("prs", []) if p["number"] not in fix)
            bug = sorted((v for v, o in r["outcome"].items() if o == "BUG" and v != "dev"), key=vkey)
            control = (bug[0] if len(bug) == 1 else f"{bug[0]} to {bug[-1]}") if bug else "none"
            ev = f" {thread_cell(thread.get(str(n)))} |" if thread else ""
            first = f"{wheel} {wheel_hashes(r, wheel, wheels)}".rstrip()
            lines.append(f"| [#{n}](https://github.com/OpenMinion/openminion/issues/{n}) {title} | {fix_cell} | {first} "
                         f"| {control} |{ev} {other} | `results/{source}/{n}.json` |")
    return "\n".join(lines) + "\n"


def not_yet(r: dict, version: str) -> bool:
    """An err cell whose every run says the code under test does not exist yet (e.g. #868 on 0.1.24), not a failed control."""
    runs = r["runs"].get(version) or []
    return r["outcome"].get(version) == "ERROR" and bool(runs) and all(
        x["rc"] == 3 and "not in this version" in x["stdout_tail"] for x in runs)


def build(issues: dict[int, dict], refusals: dict[int, dict], source: str) -> str:
    recs, _ = load_current(source)
    closed = [r["issue"] for r in recs if r["issue"] not in issues]  # closed or relabelled since the run
    recs = [r for r in recs if r["issue"] in issues]
    newest = max(json.loads((ROOT / "releases.json").read_text()), key=vkey)
    for r in recs:
        missing = [x for x in (newest, "dev") if x not in r["outcome"]]
        if missing:  # a killed or --versions subset run: its verdict is not final
            r["verdict"] = {"verdict": f"INCOMPLETE (missing: {', '.join(missing)})"}  # no first_fixed_in either
    done = [r for r in recs if not r["verdict"]["verdict"].startswith("INCOMPLETE")]
    ran = {r["issue"] for r in recs}
    refusals = {n: f for n, f in refusals.items() if n not in ran}  # a stored result beats a later failed re-extract
    counts = Counter(r["verdict"]["verdict"] for r in done)
    counts.update(f["status"] for f in refusals.values())
    if len(recs) > len(done):
        counts["INCOMPLETE"] = len(recs) - len(done)  # so the table sums to "Checks that ran"
    versions = sorted({v for r in recs for v in r["outcome"]}, key=vkey)

    lines = ["# Fixwatch report", "",
             f"Open `status:awaiting-release` issues in OpenMinion/openminion: **{len(issues)}**. "
             f"Checks that ran: **{len(recs)}**. Not in the matrix, with a typed reason: **{len(refusals)}**.", "",
             "| Verdict | Issues |", "|---|---|"]
    lines += [f"| {k} | {n} |" for k, n in counts.most_common()]
    stale = [r for r in done if r["verdict"]["verdict"] in SHIPPED]
    if stale:
        lines += ["", f"**Fix shipped in a released wheel, issue still open under awaiting-release: {len(stale)}.** "
                  "The label is often kept on purpose until the maintainer's acceptance checklist is done, "
                  "so this does not mean the label is stale. ACCEPTANCE.md shows which threads already have a published-package verification."]
    if closed:
        lines += ["", f"Left out, closed or relabelled since the run: {', '.join(f'#{n}' for n in closed)}."]

    reps = sorted({len(x) for r in recs for x in r["runs"].values() if x}) or [0]
    n = str(reps[0]) if len(reps) == 1 else f"{reps[0]}-{reps[-1]}"
    lines += ["", "## Matrix", "", f"Each cell is {n} runs: ok = fixed behaviour every time, BUG = bug every time, "
              "~ = runs disagreed, err = check could not run, n/a = the code under test is not in this release yet, "
              "inst = install failed, blank = not tested.", "",
              "| Issue | Verdict | First fixed in | " + " | ".join(versions) + " |",
              "|---|---|---|" + "---|" * len(versions)]
    for r in recs:
        v = r["verdict"]
        title = issues.get(r["issue"], {}).get("title", "")[:60].replace("|", "/")
        cells = " | ".join("inst" if x in r.get("install_error", {}) else "n/a" if not_yet(r, x)
                           else SYMBOL.get(r["outcome"].get(x, ""), "") for x in versions)
        lines.append(f"| [#{r['issue']}](https://github.com/OpenMinion/openminion/issues/{r['issue']}) {title} "
                     f"| {v['verdict']} | {v.get('first_fixed_in', '')} | {cells} |")

    if refusals:
        lines += ["", "## Not in the matrix, with a typed reason", "", "| Issue | Reason type | Why |", "|---|---|---|"]
        lines += [f"| #{n} | {f['status']} | {f['reason'][:120].replace('|', '/')} |" for n, f in sorted(refusals.items())]

    if source == "golden":  # shown once, in REPORT_GOLDEN.md
        lines += wheels_section([v for v in versions if v != "dev"], load_wheels())
    lines += ["", "## Evidence", "", "Every cell's exit codes, durations, output tails and output hashes are in "
              f"`results/{source}/<issue>.json`, with the check script's hash. Stored cells are reused, so to re-run one, delete "
              f"`results/{source}/<issue>.json` and run `uv run fixwatch matrix --source {source} --issue N --versions X`."]
    hosts = sorted({r["host"].get("os", "?") for r in recs if r.get("host")}) or ["?"]
    py = recs[0]["host"].get("python", "?") if recs and recs[0].get("host") else "?"
    lines += ["", f"Host{'s (mixed)' if len(hosts) > 1 else ''}: {', '.join(hosts)}, checks run on Python {py}."]
    return "\n".join(lines) + "\n"


BLOCK_CELL = {"FIXED": "PASS", "BUG": "FAIL", "FLAKY": "~", "ERROR": "err"}


def works_since(row: dict[str, str], released: list[str]) -> tuple[str | None, str | None]:
    """(first release of the final PASS streak, or None unless it passes on the newest release; first PASS->FAIL step).
    A release the probe never ran on breaks the streak; n/a and err cells inside it are gaps, never its ends."""
    seq = [v for v in released if row.get(v) in ("FIXED", "BUG")]
    regressed = next((f"{a} -> {b}" for a, b in zip(seq, seq[1:]) if row[a] == "FIXED" and row[b] == "BUG"), None)
    first = None
    for v in reversed(released):
        o = row.get(v)
        if o is None or o == "BUG" or (o != "FIXED" and first is None):
            break
        if o == "FIXED":
            first = v
    return first, regressed


def blocks_report() -> str:
    """BLOCKS_MATRIX.md: building-block probe x version, then one summary row per block."""
    recs, dropped = load_current("blocks")
    versions = sorted({v for r in recs for v in r["outcome"]}, key=vkey)
    released = [v for v in versions if v != "dev"]
    newest = released[-1] if released else "?"

    def cell(r: dict, v: str) -> str:
        return ("inst" if v in r.get("install_error", {}) else "n/a" if not_yet(r, v)
                else BLOCK_CELL.get(r["outcome"].get(v, ""), ""))

    def said(r: dict, v: str) -> str:  # the probe's own PASS/FAIL line on that version
        runs = r["runs"].get(v) or []
        line = next((x for x in (runs[-1]["stdout_tail"] if runs else "").splitlines() if x.startswith(("FIXED:", "BUG:"))), "")
        return line.replace("FIXED:", "PASS:", 1).replace("BUG:", "FAIL:", 1).replace("|", "/")[:200]

    rows = []
    for r in recs:
        first, regressed = works_since(r["outcome"], released)
        rows.append((r["issue"].split("__")[0], r, first, regressed))
    lines = ["# OpenMinion building blocks: what works, release by release", "",
             f"{len(recs)} probes, one per behaviour, each run in a fresh venv per release with a fresh OPENMINION_HOME "
             "and a scripted offline model (no network, no real LLM). PASS = the behaviour works, FAIL = it is broken, "
             "n/a = the API it needs is not in that release, err = the probe could not run, ~ = repeats disagreed, "
             "inst = install failed. Generated by `fixwatch report --source blocks` from `results/blocks/`.", "",
             "## Per block", "",
             f"| Block | Probes | PASS on {newest} | All probes pass since | Regressions |", "|---|---|---|---|---|"]
    for block in sorted({b for b, *_ in rows}):
        mine = [x for x in rows if x[0] == block]
        ok = sum(r["outcome"].get(newest) == "FIXED" for _, r, _, _ in mine)
        firsts = [f for *_, f, _ in mine]
        since = max(firsts, key=vkey) if all(firsts) else "not yet (fails on newest)"
        reg = ", ".join(f"{r['issue']} ({g})" for _, r, _, g in mine if g) or "none"
        lines.append(f"| {block} | {len(mine)} | {ok}/{len(mine)} | {since} | {reg} |")
    lines += ["", "## Probe x version", "",
              f"| Probe | Works on {newest} | Works since | Regressed | " + " | ".join(versions) + " |",
              "|---|---|---|---|" + "---|" * len(versions)]
    for _, r, first, regressed in rows:
        lines.append(f"| `{r['issue']}` | {'yes' if r['outcome'].get(newest) == 'FIXED' else 'no'} | {first or '-'} "
                     f"| {regressed or ''} | " + " | ".join(cell(r, v) for v in versions) + " |")
    lines += ["", f"## What each probe saw on {newest}", "", "| Probe | Result |", "|---|---|"]
    lines += [f"| `{r['issue']}` | {said(r, newest) or cell(r, newest) or 'not run'} |" for _, r, _, _ in rows]
    lines += ["", "Probe scripts: `probes/<block>__<behaviour>.py`. Every cell's exit codes and output tails are in "
              "`results/blocks/<probe>.json`; re-run one with "
              "`uv run fixwatch matrix --source blocks --issue <probe> --versions X` after deleting its result file."]
    if dropped:
        lines += ["", f"{dropped} stored results were left out because their probe changed or was deleted."]
    return "\n".join(lines) + "\n"
