"""Join bench results with the gateway ledger and render the evidence.

Output: ``summary.json`` (machine-readable) and ``REPORT.md`` (tables) in the
bench directory. Every number is recomputed from the raw JSONL files, so a
reviewer can rerun this offline on the committed evidence.
"""

from __future__ import annotations

import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path


def _jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def pct(a: int, b: int) -> str:
    return f"{100 * a / b:.0f}%" if b else "-"


def summarize(bench_dir: Path, ledger_path: Path) -> dict:
    results = [r for f in sorted(bench_dir.glob("*__*.jsonl")) for r in _jsonl(f)]
    ledger = _jsonl(ledger_path)
    calls_by_key = defaultdict(list)
    for line in ledger:
        alias = line["alias"][4:] if line["alias"].startswith("raw/") else line["alias"]
        calls_by_key[(alias, line["arm"])].append(line)

    cells: dict = {}
    for r in results:
        key = (r["alias"], r["arm"])
        c = cells.setdefault(key, {"runs": 0, "pass": 0, "outcomes": Counter(), "seconds": [], "by_task": defaultdict(lambda: [0, 0]),
                                   "llm_calls": 0, "delivered": 0, "repairs": Counter(), "would_repair": Counter(), "http_errors": 0})
        c["runs"] += 1
        c["pass"] += r["passed"]
        c["outcomes"][r["outcome"]] += 1
        c["seconds"].append(r["seconds"])
        c["by_task"][r["task"]][0] += r["passed"]
        c["by_task"][r["task"]][1] += 1
        for line in calls_by_key.get(key, []):
            if r["t0"] <= line["t"] <= r["t1"] + 1.0:
                c["llm_calls"] += 1
                c["repairs"].update(line["repairs"])
                c["would_repair"].update(line["would_repair"])
                c["http_errors"] += line["status"] != 200
                c["delivered"] += line["status"] == 200

    out = {}
    for (alias, arm), c in sorted(cells.items()):
        secs = sorted(c["seconds"])
        out[f"{alias}|{arm}"] = {
            "alias": alias, "arm": arm, "runs": c["runs"], "passed": c["pass"],
            "pass_rate": c["pass"] / c["runs"] if c["runs"] else 0,
            "outcomes": dict(c["outcomes"]),
            "p50_s": statistics.median(secs) if secs else None,
            "p95_s": secs[min(len(secs) - 1, int(0.95 * len(secs)))] if secs else None,
            "llm_calls": c["llm_calls"],
            "llm_calls_per_run": round(c["llm_calls"] / c["runs"], 1) if c["runs"] else None,
            "http_errors_seen": c["http_errors"],
            "delivered_200": c["delivered"],
            "delivered_rate": round(c["delivered"] / c["llm_calls"], 3) if c["llm_calls"] else None,
            "repairs": dict(c["repairs"]), "would_repair": dict(c["would_repair"]),
            "by_task": {t: {"passed": v[0], "runs": v[1]} for t, v in sorted(c["by_task"].items())},
        }
    return out


def render(summary: dict, meta: dict) -> str:
    aliases = sorted({v["alias"] for v in summary.values()})
    tasks = sorted({t for v in summary.values() for t in v["by_task"]})
    lines = ["# Andal conformance bench", "",
             f"Tasks: {', '.join(tasks)}. Runs per task per arm: {meta.get('runs', '?')}.",
             "Arm `raw` = same gateway, repairs off (baseline). Arm `andal` = repairs on.", "",
             "## Pass rate", "", "| Model | raw | andal | delta | raw p50 s | andal p50 s | LLM calls/run (raw/andal) | calls delivered as HTTP 200 (raw -> andal) |",
             "|---|---|---|---|---|---|---|---|"]
    for a in aliases:
        raw, an = summary.get(f"{a}|raw"), summary.get(f"{a}|andal")
        if not (raw and an):
            continue
        d = 100 * (an["pass_rate"] - raw["pass_rate"])
        lines.append(f"| {a} | {raw['passed']}/{raw['runs']} ({pct(raw['passed'], raw['runs'])}) | "
                     f"{an['passed']}/{an['runs']} ({pct(an['passed'], an['runs'])}) | {d:+.0f} pts | "
                     f"{raw['p50_s']} | {an['p50_s']} | {raw['llm_calls_per_run']} / {an['llm_calls_per_run']} | "
                     f"{raw['delivered_200']}/{raw['llm_calls']} ({pct(raw['delivered_200'], raw['llm_calls'])}) -> "
                     f"{an['delivered_200']}/{an['llm_calls']} ({pct(an['delivered_200'], an['llm_calls'])}) |")
    lines += ["", "## Pass rate by task (raw -> andal)", "", "| Task | " + " | ".join(aliases) + " |",
              "|---|" + "---|" * len(aliases)]
    for t in tasks:
        row = [t]
        for a in aliases:
            raw = summary.get(f"{a}|raw", {}).get("by_task", {}).get(t)
            an = summary.get(f"{a}|andal", {}).get("by_task", {}).get(t)
            row.append(f"{raw['passed']}/{raw['runs']} -> {an['passed']}/{an['runs']}" if raw and an else "-")
        lines.append("| " + " | ".join(row) + " |")
    lines += ["", "## Failure modes", "", "| Model | Arm | Outcomes |", "|---|---|---|"]
    for key, v in summary.items():
        lines.append(f"| {v['alias']} | {v['arm']} | " + ", ".join(f"{k}: {n}" for k, n in sorted(v["outcomes"].items())) + " |")
    lines += ["", "## What the gateway did", "",
              "`andal` column: repairs applied. `raw` column: the same repairs detected but not applied.", "",
              "| Model | Repairs applied (andal) | Would repair (raw) |", "|---|---|---|"]
    for a in aliases:
        an, raw = summary.get(f"{a}|andal", {}), summary.get(f"{a}|raw", {})
        fmt = lambda d: ", ".join(f"{k}: {n}" for k, n in sorted(d.items(), key=lambda kv: -kv[1])) or "none"
        lines.append(f"| {a} | {fmt(an.get('repairs', {}))} | {fmt(raw.get('would_repair', {}))} |")
    return "\n".join(lines) + "\n"


def write(bench_dir: Path, ledger_path: Path) -> Path:
    summary = summarize(bench_dir, ledger_path)
    meta_path = bench_dir / "meta.json"
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
    (bench_dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    report = bench_dir / "REPORT.md"
    report.write_text(render(summary, meta), encoding="utf-8")
    return report
