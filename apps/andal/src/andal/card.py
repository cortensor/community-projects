"""Per-model reliability card from ledgers: what an upstream does on its own, and what Andal made of it.

``andal card evidence/*/ledger*.jsonl --out evidence/PORTAL_CARD.md``

Raw-arm lines are single upstream attempts (repairs, retries and failover off), so they measure
the model and the service as they are. Andal-arm lines measure what reached the agent.
The error budget follows the SRE convention: budget = 1 - SLO; burn = failure rate / budget
(1.0 = exactly on budget, 10 = ten times over).
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

from .repairs import repair_class
from .report import ci

SLO = 0.95


def _kind(line: dict) -> str:
    status, err = line.get("status"), (line.get("error") or "").lower()
    if status == 200:
        return "ok"
    if "tool_contract" in err or "contract_violation" in err:
        return "tool_contract_502"
    if "capacity" in err:
        return "router_capacity"
    if status == 599:
        return "network_or_timeout"
    if status == 402:
        return "payment_402"
    return f"http_{status}"


def _pct(values: list[int], q: float):
    return round(sorted(values)[min(len(values) - 1, int(len(values) * q))] / 1000, 1) if values else None


def build(ledgers: list[str | Path]) -> dict:
    seen, by = set(), defaultdict(lambda: {"raw": [], "andal": []})
    for path in ledgers:
        for raw in Path(path).read_text(encoding="utf-8").splitlines():
            try:
                line = json.loads(raw)
            except ValueError:
                continue
            if line.get("id") in seen or not line.get("upstream_model"):
                continue
            seen.add(line.get("id"))
            arm = "raw" if line["alias"].startswith("raw/") else "andal"
            by[line["alias"].removeprefix("raw/")][arm].append(line)
    cards = {}
    for alias, arms in sorted(by.items()):
        raw, an = arms["raw"], arms["andal"]
        ok_raw = sum(l["status"] == 200 for l in raw)
        ok_an = sum(l["status"] == 200 for l in an)
        classes = Counter()
        for l in an:
            for r in l.get("repairs", []):
                classes[repair_class(r.split(":", 1)[0] if r.startswith(("retry:", "failover:", "cooldown_skip:")) else r)] += 1
        cards[alias] = {
            "raw_calls": len(raw), "raw_ok": ok_raw, "raw_ci": ci(ok_raw, len(raw)) if raw else "",
            "raw_errors": dict(Counter(_kind(l) for l in raw if l["status"] != 200).most_common()),
            "raw_p50_s": _pct([l["latency_ms"] for l in raw], 0.5), "raw_p95_s": _pct([l["latency_ms"] for l in raw], 0.95),
            "andal_calls": len(an), "andal_ok": ok_an, "andal_ci": ci(ok_an, len(an)) if an else "",
            "andal_attempts_mean": round(sum(l.get("attempts", 1) for l in an) / len(an), 2) if an else None,
            "repair_classes": dict(classes),
            "budget_burn_raw": round((1 - ok_raw / len(raw)) / (1 - SLO), 1) if raw else None,
            "budget_burn_andal": round((1 - ok_an / len(an)) / (1 - SLO), 1) if an else None,
        }
    return cards


def render(cards: dict, sources: list[str]) -> str:
    lines = ["# Reliability cards", "",
             f"Built by `andal card` from {len(sources)} committed ledger(s). *Raw* = one upstream attempt, repairs off: "
             "the model and the service as they are. *Andal* = what reached the agent. "
             f"Error-budget burn against a {SLO:.0%} success SLO (1.0 = on budget). The two columns are "
             "different calls of the same workloads (bench arms and trust-gate validator calls), not paired samples.", ""]
    def v(x, suffix=""):
        return "-" if x is None else f"{x}{suffix}"

    for alias, c in cards.items():
        lines += [f"## {alias}", "", "| | raw | with Andal |", "|---|---|---|",
                  f"| calls | {c['raw_calls']} | {c['andal_calls']} |",
                  f"| HTTP 200 | {c['raw_ok'] if c['raw_calls'] else '-'} {c['raw_ci']} | {c['andal_ok']} {c['andal_ci']} |",
                  f"| error-budget burn | {v(c['budget_burn_raw'], 'x')} | {v(c['budget_burn_andal'], 'x')} |",
                  f"| latency p50 / p95, one attempt (s) | {v(c['raw_p50_s'])} / {v(c['raw_p95_s'])} | - |",
                  f"| upstream attempts per call | 1 | {v(c['andal_attempts_mean'])} |", "",
                  "Raw failures: " + (", ".join(f"{k} {v}" for k, v in c["raw_errors"].items()) or "none") + ". "
                  "Repairs behind the Andal column: " +
                  (", ".join(f"{k} {v}" for k, v in sorted(c["repair_classes"].items())) or "none") + ".", ""]
    lines += ["Sources: " + ", ".join(f"`{s}`" for s in sources), ""]
    return "\n".join(lines)


if __name__ == "__main__":  # smallest self-check
    assert _kind({"status": 502, "error": "model_tool_contract_violation"}) == "tool_contract_502"
    assert _kind({"status": 503, "error": "router_capacity_full"}) == "router_capacity"
    assert _kind({"status": 599, "error": ""}) == "network_or_timeout"
    print("ok")
