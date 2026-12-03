"""Turn a review run into what the site serves: numbers.json (every number the site and README show),
report.json (the list) and one record per item. Run on the final commit; the site reads nothing else."""
from __future__ import annotations

import json
import re
import subprocess
from collections import Counter
from pathlib import Path

from .triage import USAGE_ONLY

CATEGORY_NAMES = {
    "doc_bug": "Docs are wrong for 0.1.25",
    "runtime_bug": "OpenMinion itself misbehaves",
    "model_output": "Model answer did not fit",
    "depends_on_earlier": "Needs an earlier step",
    "fragment": "Partial snippet, not meant to run alone",
    "placeholder": "Has a value to fill in",
    "needs_service": "Needs a key, service or extra",
    "needs_terminal": "Interactive or long-running",
    "unclear": "Cause unclear",
    "unexplained": "No verdict",
}
ORDER = list(CATEGORY_NAMES)


def _fix_ok(block: dict | None) -> bool:
    fc = (block or {}).get("fix_check") or {}
    return bool(fc.get("ok") and fc.get("runs_example", True))  # a fix that skips the example's own command is not proof


def _git(*args: str, cwd: Path) -> str:
    try:
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:  # noqa: BLE001
        return ""


def readme_block(n: dict) -> str:
    """The README's numbers, written from numbers.json so the two can never disagree."""
    a, o = n["agent"], n["oneshot"]
    cats = ", ".join(f"{CATEGORY_NAMES.get(k, k).lower()} {v}" for k, v in sorted(n["by_category"].items(), key=lambda x: -x[1]))
    lines = [
        f"- **{n['ran_as_written']} of {n['examples']}** examples in the OpenMinion {n['subject']['version']} docs ran as written "
        f"({n['pages']} pages, tag {n['subject']['tag_commit']}).",
        f"- The other {n['failed_as_written']}: {cats}.",
        f"- Rules explained {n['explained_by'].get('rule', 0)}; the OpenMinion agent investigated {a['investigated']} "
        f"and gave a verdict on {a['with_verdict']}.",
        f"- Fixes proven by re-running them in the sandbox: agent **{a['fixes_verified']} of {a['fixes_proposed']}** proposed; "
        f"one-call baseline (same facts, no tools) {o['fixes_verified']} of {o['fixes_proposed']}.",
    ]
    if "accuracy_vs_labels" in n:
        acc = n["accuracy_vs_labels"]
        lines.append(f"- Verdict category matches the author's hand label: agent {acc['agent']['correct']} of {acc['agent']['labelled']}, "
                     f"one-call baseline {acc['oneshot']['correct']} of {acc['oneshot']['labelled']}.")
    lines.append(f"- Model: {n['model']}; {a['model_calls']} agent model calls, median {a['median_seconds']} s per investigation, "
                 f"review took {n['review_seconds']} s. Source: `web/data/numbers.json`.")
    return "\n".join(lines)


def render_readme(path: Path, n: dict) -> None:
    text = path.read_text()
    a, b = "<!-- numbers:start -->", "<!-- numbers:end -->"
    if a in text and b in text:
        head, rest = text.split(a, 1)
        _, tail = rest.split(b, 1)
        path.write_text(head + a + "\n" + readme_block(n) + "\n" + b + tail)


VENV_PATH = re.compile(r"/[^\s\"']*?/\.venv/")
OLD_TTY = re.compile(r"Without a terminal it printed its usage text and exited (\d+)\. ")


def _public(text: str) -> str:
    """Published records name the interpreter's packages as <venv>/..., not the build machine's directories."""
    return VENV_PATH.sub("<venv>/", text)


def _tty_text(r: dict) -> dict:
    """Records made before the tty rule checked its wording: say 'printed its usage text' only when it did."""
    v = r.get("verdict") or {}
    if v.get("by") == "rule:tty" and not USAGE_ONLY.match(r["run"].get("output", "")):
        r = {**r, "verdict": {**v, "explanation": OLD_TTY.sub(r"Without a terminal it exited \1. ", v.get("explanation", ""))}}
    return r


def publish(review_path: Path, baseline_path: Path | None, out_dir: Path, labels_path: Path | None = None) -> dict:
    rv = json.loads(review_path.read_text())
    recs = [r for r in rv["records"] if r.get("type") == "item"]
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "items").mkdir(exist_ok=True)

    failed = [r for r in recs if not r["run"]["ok"]]
    cat = lambda r: (r.get("verdict") or {}).get("category", "unexplained")  # noqa: E731
    by_cat = Counter(cat(r) for r in failed)
    by_source = Counter(((r.get("verdict") or {}).get("by") or "none").split(":")[0] for r in failed)
    agent_items = [r for r in failed if r.get("agent")]
    one_items = [r for r in failed if r.get("oneshot")]
    agent_fixes = [r for r in agent_items if (r["agent"].get("verdict") or {}).get("fixed_code")]
    one_fixes = [r for r in one_items if (r["oneshot"].get("verdict") or {}).get("fixed_code")]
    agree = [r for r in agent_items if r.get("oneshot") and (r["agent"].get("verdict") or {}).get("category")
             == (r["oneshot"].get("verdict") or {}).get("category")]
    calls = rv.get("model_calls", [])
    agent_calls = sum(len(r["agent"].get("model_calls", [])) for r in agent_items)
    tok_in = sum((c.get("tokens") or [0, 0])[0] or 0 for c in calls)
    tok_out = sum((c.get("tokens") or [0, 0])[1] or 0 for c in calls)
    purposes = Counter(c.get("purpose", "other") for r in agent_items for c in r["agent"].get("model_calls", []))
    tools = Counter(t["event"] for r in agent_items for t in r["agent"].get("trace", []))
    approvals = [t for r in agent_items for t in r["agent"].get("trace", []) if t["event"] == "approval"]

    numbers = {
        "subject": {"package": "openminion", "version": "0.1.25", "tag_commit": "19ec40cd"},
        "examples": len(recs),
        "pages": len({r["page"] for r in recs}),
        "ran_as_written": len(recs) - len(failed),
        "failed_as_written": len(failed),
        "by_category": {k: by_cat.get(k, 0) for k in ORDER if by_cat.get(k)},
        "explained_by": dict(by_source),
        "tty_rerun": {"ran": sum(1 for r in failed if r["run"].get("tty_run")),
                      "settled": sum(1 for r in failed if (r.get("verdict") or {}).get("by") == "rule:tty")},
        "agent": {
            "investigated": len(agent_items),
            "with_verdict": sum(1 for r in agent_items if r["agent"].get("verdict")),
            "fixes_proposed": len(agent_fixes),
            "fixes_verified": sum(1 for r in agent_fixes if _fix_ok(r["agent"])),
            "model_calls": agent_calls,
            "calls_by_pass": dict(purposes),
            "tool_calls": {k: v for k, v in tools.items() if k not in ("approval", "budget", "retry", "invalid_output")},
            "revised_after_failed_fix": sum(1 for r in agent_items if r["agent"].get("first_verdict")),
            "revised_away_from_doc_bug": sum(1 for r in agent_items if r["agent"].get("first_verdict")
                                             and (r["agent"].get("verdict") or {}).get("category") != "doc_bug"),
            "fixes_set_aside": sum(1 for r in agent_items if (r["agent"].get("verdict") or {}).get("set_aside_fix")),
            "approvals_asked": len(approvals),
            "approvals_granted": sum(1 for a in approvals if a.get("approved")),
            "median_seconds": sorted(r["agent"].get("seconds", 0) for r in agent_items)[len(agent_items) // 2] if agent_items else 0,
        },
        "oneshot": {
            "asked": len(one_items),
            "with_verdict": sum(1 for r in one_items if r["oneshot"].get("verdict")),
            "fixes_proposed": len(one_fixes),
            "fixes_verified": sum(1 for r in one_fixes if _fix_ok(r["oneshot"])),
        },
        "agent_oneshot_same_category": len(agree),
        "tokens": {"input": tok_in, "output": tok_out},
        "model": rv.get("agent_model"),
        "sandbox_model": rv.get("sandbox_model"),
        "review_seconds": round((rv.get("finished") or 0) - (rv.get("started") or 0)),
        "review_finished": rv.get("finished"),
        "docsrun_commit": rv.get("docsrun_commit") or _git("rev-parse", "--short", "HEAD", cwd=Path(__file__).parent),
    }
    if baseline_path and baseline_path.exists():
        b = json.loads(baseline_path.read_text())["results"]
        numbers["baseline_run"] = {"examples": len(b), "ran": sum(1 for x in b.values() if x["ok"])}
    if labels_path and labels_path.exists():
        labels = json.loads(labels_path.read_text())
        def acc(key):
            hit = tot = 0
            for r in failed:
                lab = labels.get(r["id"])
                v = ((r.get(key) or {}).get("verdict") or {}).get("category") if key in ("agent", "oneshot") else None
                if lab and v:
                    tot += 1
                    hit += v == lab["category"]
            return {"correct": hit, "labelled": tot}
        numbers["accuracy_vs_labels"] = {"agent": acc("agent"), "oneshot": acc("oneshot"), "labels": len(labels)}

    labels_all = json.loads(labels_path.read_text()) if labels_path and labels_path.exists() else {}
    report = []
    for r in recs:
        r = _tty_text(r)
        if r["id"] in labels_all:
            r = {**r, "author_label": labels_all[r["id"]]}
        v = r.get("verdict") or {}
        report.append({"id": r["id"], "page": r["page"], "line": r["line"], "kind": r["kind"],
                       "head": r["code"].strip().splitlines()[0][:110] if r["code"].strip() else "",
                       "ok": r["run"]["ok"], "category": None if r["run"]["ok"] else cat(r), "by": v.get("by"),
                       "fix_verified": _fix_ok(r.get("agent"))})
        (out_dir / "items" / f"{r['id']}.json").write_text(_public(json.dumps(r, indent=1)))
    (out_dir / "report.json").write_text(json.dumps({"categories": CATEGORY_NAMES, "items": report}, indent=1))
    (out_dir / "numbers.json").write_text(json.dumps(numbers, indent=1))
    return numbers
