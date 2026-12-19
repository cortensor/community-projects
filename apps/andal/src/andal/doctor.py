"""Andal Doctor: read the gateway ledger, diagnose each model, propose a profile.

Deterministic rules over recorded traffic, so the diagnosis is reproducible
offline from a committed ledger.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from .repairs import repair_class

ADVICE = {
    "retry:upstream_tool_validation_400": "Upstream rejected a sampled tool call with HTTP 400 (provider-side schema "
        "validation, openminion#1230). Keep max_retries >= 2: the resample usually passes.",
    "unknown_tool_call_dropped": "Model called tools that were not offered (often OpenMinion internals). Andal drops "
        "them; without that the runtime receives an invalid call.",
    "forced_tool_call_from_content": "Model wrote the forced tool's arguments as text instead of a tool call. Andal "
        "converts the text into the call.",
    "retry:empty": "Model returned an empty message. Andal resamples.",
    "retry:forced_tool_missing": "tool_choice forced a tool but the model answered without it. Andal resamples.",
    "max_tokens_escalated": "Reasoning consumed the whole max_tokens budget and returned nothing. Raise max_tokens_floor.",
    "task_update_normalized": "Model broke OpenMinion's task_update contract (e.g. 'update' on an absent task), which "
        "surfaces as 'Please restate the current task' (openminion#719/#895). Andal fixes the unambiguous cases.",
    "retry:upstream_tool_contract": "Cortensor Portal rejected the model's tool arguments server-side (HTTP 502 "
        "model_tool_contract_violation, without returning them). Andal re-asks for plain JSON arguments and builds "
        "the call itself (forced_tool_emulated).",
    "retry:network": "Upstream timed out or dropped the connection. Configure fallbacks and hedging for this model.",
    "failover": "The primary upstream failed and Andal served the call from the next fallback model.",
    "tool_args_schema_conformed": "Tool arguments violated the offered schema (null for a non-nullable optional, "
        "unknown keys). This is what made the closure judge report 'judgment unavailable'.",
}


def load(ledger: str | Path) -> list[dict]:
    p = Path(ledger)
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []


def diagnose(lines: list[dict]) -> dict:
    by_model = defaultdict(list)
    for line in lines:
        alias = line["alias"][4:] if line["alias"].startswith("raw/") else line["alias"]
        by_model[alias].append(line)
    out = {}
    for alias, rows in sorted(by_model.items()):
        n = len(rows)
        fixes, would, errors = Counter(), Counter(), Counter()
        escalated_to = 0
        for r in rows:
            fixes.update(x.split(":")[0] if x.startswith(("max_tokens", "failover")) else x for x in r["repairs"])
            would.update(r["would_repair"])
            if r["status"] != 200:
                errors[str(r["status"])] += 1
            if any(x.startswith("max_tokens") for x in r["repairs"]):
                escalated_to = max(escalated_to, r.get("max_tokens") or 0)
        defects = fixes + would
        needs = sum(1 for r in rows if r["repairs"] or r["would_repair"])
        profile = {"max_retries": 2 if defects else 1}
        if escalated_to:
            profile["max_tokens_floor"] = escalated_to
        lenient = sum(v for k, v in defects.items() if repair_class(k) == "lenient")
        if n >= 10 and not lenient:
            # nothing this model said ever had to be changed or dropped: fail closed (openminion#1286)
            profile["strict"] = True
        latencies = sorted(r["latency_ms"] for r in rows)
        failed = sum(r["status"] != 200 for r in rows)
        if n >= 5 and failed / n >= 0.2:
            # an unreliable upstream: start a backup request at its median latency
            profile["hedge_after_seconds"] = max(5, round(latencies[n // 2] / 1000))
        out[alias] = {
            "resample_outcomes": resample_outcomes(rows),
            "hedge_estimate": hedge_estimate(rows, profile.get("hedge_after_seconds") or (latencies[n // 2] / 1000 if n else 0)),
            "calls": n,
            "calls_needing_repair": needs,
            "lenient_repairs": lenient,
            "repair_rate": round(needs / n, 3) if n else 0,
            "http_errors": dict(errors),
            "p50_latency_ms": latencies[n // 2] if n else None,
            "p95_latency_ms": latencies[min(n - 1, int(n * 0.95))] if n else None,
            "failure_rate": round(failed / n, 3) if n else 0,
            "defects": dict(defects.most_common()),
            "advice": [ADVICE[k] for k, _ in defects.most_common() if k in ADVICE],
            "profile": profile,
        }
    return out


CONTENT_RETRIES = ("retry:empty", "retry:forced_tool_missing", "retry:forced_tool_args_incomplete",
                   "retry:forced_tool_args_invalid", "retry:upstream_tool_contract")


def resample_outcomes(rows: list[dict]) -> dict:
    """Did resampling after a bad answer end in a delivered answer, with vs without re-ask?

    Ledgers written before re-ask existed are all "blind". Comparing the two on live traffic
    is how the re-ask claim gets measured rather than asserted."""
    out = {"with_reask": [0, 0], "blind": [0, 0]}
    for r in rows:
        if r["alias"].startswith("raw/") or not any(x in CONTENT_RETRIES for x in r["repairs"]):
            continue
        key = "with_reask" if "reask_with_error" in r["repairs"] else "blind"
        out[key][1] += 1
        out[key][0] += r["status"] == 200
    return out


def hedge_estimate(rows: list[dict], after_s: float) -> dict:
    """What hedging at ``after_s`` could have saved, from recorded attempts (an upper bound).

    A call whose first upstream attempt failed after more than ``after_s`` would, with a
    hedge, have had a backup in flight from ``after_s`` on. The saving counted is the time
    the failing attempt ran past that point; the backup's own latency is not subtracted,
    which is why this is an upper bound, not a promise."""
    hit, saved = 0, 0.0
    for r in rows:
        trail = r.get("trail") or []
        if not trail or r["alias"].startswith("raw/"):
            continue
        _alias, status, ms = trail[0]
        if status != 200 and ms / 1000 > after_s:
            hit += 1
            saved += ms / 1000 - after_s
    return {"after_seconds": round(after_s, 1), "calls_affected": hit, "seconds_saved_upper_bound": round(saved)}


def render(diag: dict) -> str:
    lines = ["# Andal Doctor", ""]
    for alias, d in diag.items():
        lines += [f"## {alias}", "",
                  f"{d['calls']} LLM calls, {d['calls_needing_repair']} needed a repair "
                  f"({100 * d['repair_rate']:.0f}%), p50 {d['p50_latency_ms']} ms, HTTP errors {d['http_errors'] or 'none'}.", ""]
        lines += [f"- `{k}` x{v}" for k, v in d["defects"].items()] or ["- no defects seen"]
        lines += [""] + [f"> {a}" for a in d["advice"]]
        ro = d.get("resample_outcomes") or {}
        parts = [f"{k.replace('_', ' ')} {v[0]}/{v[1]} delivered" for k, v in ro.items() if v[1]]
        if parts:
            lines += ["", "Resamples after a bad answer: " + "; ".join(parts) + "."]
        h = d.get("hedge_estimate") or {}
        if h.get("calls_affected"):
            lines += ["", f"Hedging after {h['after_seconds']} s would have started a backup on "
                      f"{h['calls_affected']} call(s) whose first attempt failed late: up to "
                      f"{h['seconds_saved_upper_bound']} s of waiting saved (upper bound)."]
        if d["profile"].get("strict"):
            lines += ["", "No lenient repair was ever needed, so `strict: true` costs nothing here: "
                      "off-schema calls are re-asked instead of edited."]
        elif d.get("lenient_repairs"):
            lines += ["", f"{d['lenient_repairs']} lenient repair(s) seen: `strict: true` would re-ask those calls "
                      "instead (measure with `andal replay --strict`)."]
        lines += ["", "Suggested gateway profile: `" + json.dumps(d["profile"]) + "`", ""]
    return "\n".join(lines)


def apply(diag: dict, config_path: str | Path) -> Path:
    """Write each model's suggested profile into the gateway config (closing the loop:
    observe in the ledger -> diagnose -> tune the gateway). Other settings are kept."""
    path = Path(config_path)
    cfg = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
    models = cfg.setdefault("models", {})
    from .gateway import DEFAULT_CONFIG
    for alias, d in diag.items():
        mine = models.get(alias, {})
        if not isinstance(mine, dict):
            continue  # removed in the config ("alias": null): keep it removed
        base = dict(DEFAULT_CONFIG["models"].get(alias, {}), **mine)
        if not base:
            continue  # not a gateway alias (e.g. a model id passed straight through)
        models[alias] = dict(base, **d["profile"])
    path.write_text(json.dumps(cfg, indent=1) + "\n", encoding="utf-8")
    return path
