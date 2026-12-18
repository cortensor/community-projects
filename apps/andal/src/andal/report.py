"""Join bench results with the gateway ledger and render the evidence.

Output: ``summary.json`` (machine-readable) and ``REPORT.md`` (tables) in the
bench directory. Every number is recomputed from the raw JSONL files, so a
reviewer can rerun this offline on the committed evidence.
"""

from __future__ import annotations

import html
import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path


def _jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def pct(a: int, b: int) -> str:
    return f"{100 * a / b:.0f}%" if b else "-"


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for k successes in n trials (honest at small n, unlike k/n +- 2se)."""
    if not n:
        return 0.0, 1.0
    p = k / n
    mid = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return round(max(0.0, mid - half), 3), round(min(1.0, mid + half), 3)


def ci(k: int, n: int) -> str:
    lo, hi = wilson(k, n)
    return f"[{lo:.0%}–{hi:.0%}]"


def pass_hat_k(by_task: dict, k: int) -> float | None:
    """tau-bench's pass^k: the chance that all k runs of a task pass, averaged over tasks.

    Unbiased per task as C(c, k) / C(n, k) for c passes in n runs. pass^1 is the pass rate;
    a reliable agent keeps pass^k high as k grows, a lucky one does not."""
    vals = [math.comb(v[0], k) / math.comb(v[1], k) for v in by_task.values() if v[1] >= k]
    return round(sum(vals) / len(vals), 3) if vals else None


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
                                   "llm_calls": 0, "delivered": 0, "repairs": Counter(), "would_repair": Counter(), "http_errors": 0,
                                   "tokens": 0, "traj": [0, 0]})
        c["runs"] += 1
        c["pass"] += r["passed"]
        c["outcomes"][r["outcome"]] += 1
        c["seconds"].append(r["seconds"])
        c["by_task"][r["task"]][0] += r["passed"]
        c["by_task"][r["task"]][1] += 1
        traj = r.get("trajectory_ok")
        if traj is None and "tool_log" in r:  # results written before the field existed
            from .bench import trajectory_ok
            traj = trajectory_ok(r["task"], r["tool_log"])
        if traj is not None:
            c["traj"][0] += bool(traj)
            c["traj"][1] += 1
        for line in calls_by_key.get(key, []):
            if r["t0"] <= line["t"] <= r["t1"] + 1.0:
                c["llm_calls"] += 1
                c["repairs"].update(line["repairs"])
                c["would_repair"].update(line["would_repair"])
                c["http_errors"] += line["status"] != 200
                c["delivered"] += line["status"] == 200
                c["tokens"] += (line.get("prompt_tokens") or 0) + (line.get("completion_tokens") or 0)

    out = {}
    for (alias, arm), c in sorted(cells.items()):
        secs = sorted(c["seconds"])
        out[f"{alias}|{arm}"] = {
            "alias": alias, "arm": arm, "runs": c["runs"], "passed": c["pass"],
            "pass_rate": c["pass"] / c["runs"] if c["runs"] else 0,
            "pass_ci95": wilson(c["pass"], c["runs"]),
            "delivered_ci95": wilson(c["delivered"], c["llm_calls"]),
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
            "tokens": c["tokens"],
            # cost of an outcome, not of a request: a cheap call that needs retries is not cheap
            "tokens_per_pass": round(c["tokens"] / c["pass"]) if c["pass"] else None,
            "seconds_per_pass": round(sum(c["seconds"]) / c["pass"], 1) if c["pass"] else None,
            "trajectory_ok": c["traj"][0], "trajectory_checked": c["traj"][1],
            "pass_hat_k": {k: pass_hat_k(c["by_task"], k) for k in range(1, max(v[1] for v in c["by_task"].values()) + 1)}
            if c["by_task"] else {},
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
        lines.append(f"| {a} | {raw['passed']}/{raw['runs']} ({pct(raw['passed'], raw['runs'])}) {ci(raw['passed'], raw['runs'])} | "
                     f"{an['passed']}/{an['runs']} ({pct(an['passed'], an['runs'])}) {ci(an['passed'], an['runs'])} | {d:+.0f} pts | "
                     f"{raw['p50_s']} | {an['p50_s']} | {raw['llm_calls_per_run']} / {an['llm_calls_per_run']} | "
                     f"{raw['delivered_200']}/{raw['llm_calls']} ({pct(raw['delivered_200'], raw['llm_calls'])}) "
                     f"{ci(raw['delivered_200'], raw['llm_calls'])} -> "
                     f"{an['delivered_200']}/{an['llm_calls']} ({pct(an['delivered_200'], an['llm_calls'])}) "
                     f"{ci(an['delivered_200'], an['llm_calls'])} |")
    lines += ["", "Brackets: 95% Wilson interval. Where the raw and andal intervals overlap, this run alone "
              "does not show a difference; more runs are needed.",
              "", "## Pass rate by task (raw -> andal)", "", "| Task | " + " | ".join(aliases) + " |",
              "|---|" + "---|" * len(aliases)]
    for t in tasks:
        row = [t]
        for a in aliases:
            raw = summary.get(f"{a}|raw", {}).get("by_task", {}).get(t)
            an = summary.get(f"{a}|andal", {}).get("by_task", {}).get(t)
            row.append(f"{raw['passed']}/{raw['runs']} -> {an['passed']}/{an['runs']}" if raw and an else "-")
        lines.append("| " + " | ".join(row) + " |")
    lines += ["", "## Cost per passed task and tool trajectory", "",
              "Tokens and wall-clock seconds spent per *passed* task (all calls of the arm, failed ones included). "
              "Trajectory: runs whose expected tools were called in order, checked apart from the answer.", "",
              "| Model | Arm | tokens | tokens/pass | seconds/pass | trajectory OK |", "|---|---|---|---|---|---|"]
    for v in summary.values():
        lines.append(f"| {v['alias']} | {v['arm']} | {v['tokens']} | {v['tokens_per_pass'] or '-'} | "
                     f"{v['seconds_per_pass'] or '-'} | {v['trajectory_ok']}/{v['trajectory_checked']} |")
    if any(len(v.get("pass_hat_k") or {}) > 1 for v in summary.values()):
        ks = sorted({k for v in summary.values() for k in v["pass_hat_k"]})
        lines += ["", "## Consistency: pass^k", "",
                  "Chance that all k runs of a task pass (tau-bench), averaged over tasks. Reliability is pass^k "
                  "staying high as k grows.", "", "| Model | Arm | " + " | ".join(f"pass^{k}" for k in ks) + " |",
                  "|---|---|" + "---|" * len(ks)]
        for v in summary.values():
            lines.append(f"| {v['alias']} | {v['arm']} | " +
                         " | ".join(str(v["pass_hat_k"].get(k, "-")) for k in ks) + " |")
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
    lines += ["", "### How far the repairs reach", "",
              "*Lossless* re-encodes the model's own answer. *Lenient* changes or drops something it said, a policy "
              "choice OpenMinion's maintainers do not make in the runtime (openminion#1286); `strict: true` turns it "
              "off. *Transport* (retry, failover, re-ask, emulation) leaves the answer to the model.", "",
              "| Model | lossless | lenient | transport |", "|---|---|---|---|"]
    from .repairs import repair_class
    for a in aliases:
        by = Counter()
        for rid, n in summary.get(f"{a}|andal", {}).get("repairs", {}).items():
            by[repair_class(rid.split(":", 1)[0] if rid.startswith(("retry:", "failover:", "cooldown_skip:")) else rid)] += n
        lines.append(f"| {a} | {by['lossless']} | {by['lenient']} | {by['transport']} |")
    return "\n".join(lines) + "\n"


# docs/logo.svg, reduced: the shield and the check
FAVICON = ("%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 512 512'%3E%3Crect width='512' height='512' rx='112' "
           "fill='%230f172a'/%3E%3Cpath d='M256 70 L404 124 V246 C404 342 342 410 256 446 C170 410 108 342 108 246 V124 Z' "
           "fill='none' stroke='%23f97316' stroke-width='30'/%3E%3Cpath d='M176 362 L256 152 L336 362' fill='none' "
           "stroke='%23f8fafc' stroke-width='38' stroke-linecap='round'/%3E%3C/svg%3E")


def render_html(summary: dict, title: str) -> str:
    """One self-contained page: raw vs andal bars with 95% intervals. No JS, no dependencies."""
    def bar(k: int, n: int, cls: str) -> str:
        lo, hi = wilson(k, n)
        rate = k / n if n else 0
        return (f'<div class="track"><div class="ci" style="left:{lo:.1%};width:{hi - lo:.1%}"></div>'
                f'<div class="bar {cls}" style="width:{rate:.1%}"></div></div><span>{k}/{n} ({rate:.0%})</span>')
    rows = []
    for a in sorted({v["alias"] for v in summary.values()}):
        raw, an = summary.get(f"{a}|raw"), summary.get(f"{a}|andal")
        if not (raw and an):
            continue
        for label, kr, nr, ka, na in (("tasks passed", raw["passed"], raw["runs"], an["passed"], an["runs"]),
                                      ("calls delivered (HTTP 200)", raw["delivered_200"], raw["llm_calls"],
                                       an["delivered_200"], an["llm_calls"])):
            rows.append(f"<tr><th>{html.escape(a)}<small>{label}</small></th>"
                        f"<td>raw {bar(kr, nr, 'raw')}</td><td>andal {bar(ka, na, 'andal')}</td></tr>")
    return f"""<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>{html.escape(title)}</title><link rel="icon" href="data:image/svg+xml,{FAVICON}">
<style>body{{font:15px/1.4 system-ui,sans-serif;max-width:960px;margin:2rem auto;padding:0 1rem;color:#1d2433}}
table{{border-collapse:collapse;width:100%}}th,td{{padding:.6rem;border-bottom:1px solid #e3e6ec;text-align:left;vertical-align:middle}}
th small{{display:block;font-weight:400;color:#5b6475}}.track{{position:relative;height:14px;background:#f0f2f5;border-radius:3px;margin:.2rem 0}}
.bar{{position:absolute;top:3px;height:8px;border-radius:2px}}.raw{{background:#8a94a6}}.andal{{background:#2f6fde}}
.ci{{position:absolute;top:0;height:14px;background:rgba(47,111,222,.15);border-left:1px solid #9bb5e8;border-right:1px solid #9bb5e8}}
td span{{font-variant-numeric:tabular-nums;color:#39414f}}</style>
<h1>{html.escape(title)}</h1><p>Bars: observed rate. Shaded band: 95% Wilson interval. Same gateway and
transport on both arms; <code>raw</code> has repairs, retries and failover off.</p>
<table>{''.join(rows)}</table><p>Full tables: REPORT.md. Recompute: <code>andal report &lt;dir&gt;</code>.</p></html>
"""


def write(bench_dir: Path, ledger_path: Path) -> Path:
    summary = summarize(bench_dir, ledger_path)
    meta_path = bench_dir / "meta.json"
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
    (bench_dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    report = bench_dir / "REPORT.md"
    report.write_text(render(summary, meta), encoding="utf-8")
    (bench_dir / "REPORT.html").write_text(render_html(summary, f"Andal bench: {bench_dir.name}"), encoding="utf-8")
    return report
