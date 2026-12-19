"""Why did a turn fail? Match each failed bench turn to the ledger calls inside it, then name the cause.

``andal explain runs/bench/<dir>/<alias>__<arm>.jsonl --ledger runs/ledger.jsonl``

The agent's user sees one reply ("Please restate the current task", "I couldn't provide a grounded
current ... answer"). The ledger sees every upstream call behind it, so it can tell a provider out of
credit from a contract slip from a freshness veto. Arms run in parallel, so calls are matched by
arm (the alias prefix) and time window.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

# (test on the turn, cause, what to do) in priority order; the first match wins
RULES = [
    (lambda t, c: c["status"].get(402), "provider billing error (HTTP 402) inside the turn",
     "add credit, or configure a fallback model; the reply shown to the user does not say this"),
    (lambda t, c: c["status"].get(503) or c["status"].get(429) or "router_capacity" in c["errors"],
     "provider capacity (429/503, router_capacity_full)", "failover, retry budget, or wait (finding 24)"),
    (lambda t, c: c["status"].get(599), "network error or timeout", "raise timeout_seconds or hedge"),
    (lambda t, c: "task_update_normalized" in c["fixes"] and "restate the current task" in t,
     "task_update contract slip (openminion#719, #927)", "Andal repairs this; run the andal arm"),
    (lambda t, c: "restate the current task" in t or "could not safely update the task" in t,
     "task_update rejected by the runtime", "see openminion#719, #895, #927"),
    (lambda t, c: "exact-date evidence" in t or "live-data evidence" in t,
     "freshness verifier veto (openminion#726): the classifier asked for live or dated evidence",
     "return tool results as a dict with a dated key such as observed_at; a plain string never counts"),
    (lambda t, c: "closure judgment unavailable" in t, "closure judge failed",
     "see openminion#1286; check the closure call's status in the ledger"),
    (lambda t, c: "unexecutable_tool_envelope" in t, "tool-call markup in a step that offers no tools",
     "Andal re-asks (markup_without_tools); see openminion#1215"),
]


def _calls(ledger: list[dict], row: dict) -> list[dict]:
    raw = row["arm"] == "raw"
    return [l for l in ledger if row["t0"] <= float(l["t"]) <= row["t1"] + 1
            and l["alias"].startswith("raw/") == raw]


def diagnose(row: dict, calls: list[dict]) -> tuple[str, str]:
    text = f"{row.get('text') or ''} {row.get('detail') or ''}".lower()
    ctx = {"status": Counter(int(c["status"]) for c in calls),
           "errors": " ".join(c.get("error") or "" for c in calls).lower(),
           "fixes": {r for c in calls for r in (c.get("repairs") or []) + (c.get("would_repair") or [])}}
    for test, cause, action in RULES:
        if test(text, ctx):
            return cause, action
    return "no upstream or contract signal in the ledger", "the model's own answer: read the trace"


def explain(bench: str | Path, ledger: str | Path) -> list[dict]:
    led = [json.loads(l) for l in Path(ledger).read_text(encoding="utf-8").splitlines() if l.strip()]
    out = []
    for raw in Path(bench).read_text(encoding="utf-8").splitlines():
        row = json.loads(raw)
        if row.get("passed"):
            continue
        calls = _calls(led, row)
        cause, action = diagnose(row, calls)
        out.append({"run": row["run"], "task": row["task"], "arm": row["arm"], "outcome": row["outcome"],
                    "calls": len(calls), "statuses": dict(Counter(int(c["status"]) for c in calls)),
                    "cause": cause, "action": action})
    return out


def render(rows: list[dict]) -> str:
    if not rows:
        return "No failed turns."
    lines = ["| run | task | arm | outcome | calls (status) | cause | what to do |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        st = ", ".join(f"{k}x{v}" for k, v in sorted(r["statuses"].items()))
        lines.append(f"| {r['run']} | {r['task']} | {r['arm']} | {r['outcome']} | {r['calls']} ({st}) | {r['cause']} | {r['action']} |")
    causes = Counter(r["cause"] for r in rows)
    lines += ["", "Causes: " + "; ".join(f"{k} x{v}" for k, v in causes.most_common()) + "."]
    return "\n".join(lines)


if __name__ == "__main__":
    row = {"arm": "andal", "text": "I could not safely update the task conditions. Please restate the current task."}
    assert diagnose(row, [{"status": 402}])[0].startswith("provider billing")
    assert "contract slip" in diagnose(row, [{"status": 200, "repairs": ["task_update_normalized"]}])[0]
    print("ok")
