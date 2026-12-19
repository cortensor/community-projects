"""Real readings on a provider-matrix column: the last maintainer message of a few open pull requests.

The matrix probes (scripts/provider_matrix.py) use made-up inputs. This adds the job the sweep really gives a
model on pull requests (ADR 0027): read the newest maintainer message and answer "does it ask the author for
something?", with a quote when it does. The pull requests, the snapshot folder and the reference answers are in
config/ops.toml [matrix.readings]; the reference is the stored reading in the open pull requests fixture, which
the hand reading agrees with on the chosen ones. Each reading is a fresh turn (no cache), one request at a time.

The saved report keeps numbers, answers, times and tokens only: no message text, title or name.

    (set -a; . <file with the preset key>; set +a; uv run python scripts/provider_readings.py --provider cortensor-portal)
    uv run python scripts/provider_readings.py --table   # the LEARNED.md Portal table from the saved report
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from followthrough import config


def pick(snapshot: dict[str, Any], reference: dict[str, Any], numbers: list[int]) -> list[dict[str, Any]]:
    """The configured pull requests with the reference answer; a message newer than the reference is refused."""
    messages = {t["number"]: t.get("last_maintainer_message") for t in snapshot["threads"]}
    answers = {t["number"]: t.get("verdict") for t in reference["threads"]}
    chosen = []
    for number in numbers:
        message, answer = messages.get(number), answers.get(number)
        if not message or not answer:
            raise ValueError(f"#{number}: no maintainer message in the snapshot or no reference answer")
        if message["at"] > reference["as_of"]:
            raise ValueError(f"#{number}: the message is newer than the reference answers ({reference['as_of']})")
        chosen.append({"number": number, "kind": message["kind"], "expected": bool(answer["asks_author"])})
    return chosen


def score(item: dict[str, Any], verdict: Any, seconds: float, tokens: tuple[int, int]) -> dict[str, Any]:
    """One run: the model's answer against the reference. "asks" passes only with a quote found in the message."""
    if verdict is None:
        answer, ok = None, False
    else:
        answer = bool(verdict.asks_author)
        ok = answer == item["expected"] and (verdict.quoted or not answer)
    return {"number": item["number"], "kind": item["kind"], "expected": item["expected"], "answer": answer,
            "quoted": None if verdict is None else bool(verdict.quoted), "ok": ok, "seconds": round(seconds, 1),
            "input": tokens[0], "output": tokens[1]}


def add_runs(report: dict[str, Any], name: str, runs: list[dict[str, Any]], meta: dict[str, Any]) -> dict[str, Any]:
    """Append runs to report["readings"][name]; the other columns and the matrix stay as they are."""
    out = json.loads(json.dumps(report))
    column = out.setdefault("readings", {}).setdefault(name, {"runs": []})
    column.update({k: v for k, v in meta.items() if k != "runs"})
    column["runs"] = column["runs"] + runs
    column["passed"] = sum(r["ok"] for r in column["runs"])
    return out


def summary(runs: list[dict[str, Any]]) -> tuple[int, int, float, float]:
    """Runs, passed, median and slowest seconds."""
    seconds = [r["seconds"] for r in runs]
    return len(runs), sum(bool(r["ok"]) for r in runs), statistics.median(seconds), max(seconds)


def table(report: dict[str, Any], name: str, rows: dict[str, str], reading_row: str) -> str:
    """The LEARNED.md Portal table: one row per matrix probe, then the real readings, all from the saved report."""
    lines = ["| What I ran | Runs | Passed | Median time | Slowest |", "|---|---|---|---|---|"]
    cells = [(label, report["providers"][name][block]["runs"]) for block, label in rows.items()]
    cells.append((reading_row, report["readings"][name]["runs"]))
    for label, runs in cells:
        n, passed, median, slowest = summary(runs)
        lines.append(f"| {label} | {n} | {passed} | {median:.0f} s | {slowest:.0f} s |")
    return "\n".join(lines)


def _saw(runs: list[dict[str, Any]]) -> str:
    """What the failed runs saw, each distinct outcome once with its count; refusals before a rerun counted apart."""
    seen: dict[str, int] = {}
    for r in runs:
        if not r["ok"]:
            key = r.get("seen") or "no verdict"
            seen[key] = seen.get(key, 0) + 1
    parts = [f"{n}× {key}" for key, n in seen.items()] or ["none"]
    earlier = sum(len(r.get("earlier", [])) for r in runs)
    if earlier:
        parts.append(f"{earlier} earlier refusal(s) run again")
    return "; ".join(parts)


def compare(report: dict[str, Any], before: str, after: str, rows: dict[str, str], reading_row: str) -> str:
    """The LEARNED.md before/after table: the rows the `after` column ran, against the same rows of `before`."""
    cols = report.get("columns", {})
    head = (f"| What I ran | Fact extraction on, {cols[before]['date']} | Fact extraction off, {cols[after]['date']} "
            "| Seconds per run (off) | What the failed runs saw (off) |")
    lines = [head, "|---|---|---|---|---|"]
    pairs = [(label, report["providers"][before][block]["runs"], report["providers"][after][block]["runs"])
             for block, label in rows.items() if block in report["providers"][after]]
    readings = report.get("readings", {})
    if after in readings:
        pairs.append((reading_row, readings[before]["runs"], readings[after]["runs"]))
    for label, old, new in pairs:
        seconds = ", ".join(f"{r['seconds']:.0f}" for r in new)
        lines.append(f"| {label} | {sum(bool(r['ok']) for r in old)} of {len(old)} "
                     f"| {sum(bool(r['ok']) for r in new)} of {len(new)} | {seconds} | {_saw(new)} |")
    return "\n".join(lines)


def run(name: str, matrix: dict[str, Any], readings: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Each chosen pull request `repeats` times, one fresh turn each, through the column's preset."""
    from provider_matrix import home, preset_settings

    from followthrough import pr_reading
    from followthrough.spend import Spend

    spec = matrix["presets"][name]
    provider, settings = preset_settings(spec["preset"])
    model, timeout_s = settings["model"], float(spec["timeout_s"])
    folder = ROOT / readings["snapshot_dir"]
    snapshot_path = max(folder.glob("*.json"))
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    chosen = pick(snapshot, json.loads((ROOT / readings["reference"]).read_text(encoding="utf-8")),
                  list(readings["numbers"]))
    models = {**config.load("models"), "max_concurrency": 1,
              "profiles": {"reader": {"model": model, "timeout_s": timeout_s}}}
    prices = {"models": {model: dict(readings["price"])}}
    spend = Spend(ROOT, f"readings-{name}-" + datetime.now(UTC).strftime("%Y%m%dT%H%MZ"), prices=prices)
    policy = config.load("policy")
    runs: list[dict[str, Any]] = []
    with home(provider, settings=settings, brain=spec.get("brain")) as path, tempfile.TemporaryDirectory() as scratch:
        for _ in range(int(readings["repeats"])):
            for item in chosen:
                fresh = {**policy, "open_prs": {**policy["open_prs"], "readings_cache": str(Path(scratch) / "c.json")}}
                Path(scratch, "c.json").unlink(missing_ok=True)
                started = time.monotonic()
                report = pr_reading.read_last_messages(snapshot, [item["number"]], root=ROOT, config_path=Path(path),
                                                       spend=spend, now=datetime.now(UTC), policy=fresh,
                                                       models=models)
                counts = report.counts()
                runs.append(score(item, report.verdicts.get(item["number"]), time.monotonic() - started,
                                  (counts["input_tokens"], counts["output_tokens"])))
                print(json.dumps(runs[-1]), file=sys.stderr, flush=True)  # a run cut short keeps what it read
    meta = {"date": datetime.now(UTC).strftime("%Y-%m-%d"), "model": model, "timeout_s": timeout_s,
            "preset": spec["preset"], "snapshot": snapshot.get("taken_at", snapshot_path.stem),
            "reference": readings["reference"],  # no USD: the ledger books a failed turn at its reserve
            "command": f"uv run python scripts/provider_readings.py --provider {name}"}
    if spec.get("brain"):
        meta["brain"] = spec["brain"]
    return runs, meta


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", help="a column from config/ops.toml [matrix.presets]")
    parser.add_argument("--table", action="store_true", help="print the LEARNED.md table for the saved report")
    parser.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"),
                        help="print the LEARNED.md before/after table of two saved columns")
    args = parser.parse_args()
    matrix = config.load("ops")["matrix"]
    readings = matrix["readings"]
    out = ROOT / matrix["file"]
    report = json.loads(out.read_text(encoding="utf-8"))
    name = args.provider or readings["column"]
    if args.compare:
        print(compare(report, *args.compare, matrix["blocks_short"], readings["row"]))
        return 0
    if args.table:
        print(table(report, name, matrix["blocks_short"], readings["row"]))
        return 0
    if name not in matrix.get("presets", {}):
        print(f"--provider takes a column from config/ops.toml [matrix.presets], not {name}", file=sys.stderr)
        return 2
    runs, meta = run(name, matrix, readings)
    report = add_runs(json.loads(out.read_text(encoding="utf-8")), name, runs, meta)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["readings"][name], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
