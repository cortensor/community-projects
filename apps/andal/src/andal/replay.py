"""Offline replay of recorded gateway traffic: re-check every claim without keys or network.

Each trace (written when ``ANDAL_TRACE_DIR`` is set) keeps the agent's request and every
upstream answer the gateway received, in order. Replay feeds those recorded answers
back through a fresh ``Gateway`` (same config, no sleeping) and compares:

* ``raw_usable``   - would the agent have got a usable answer from the first upstream reply
                     as-is? That is what the agent sees without Andal.
* ``andal_usable`` - is the answer the gateway produces from the same replies usable?
* ``matches``      - does the replayed answer hash to what was delivered live? A replay
                     that diverges means the trace and the code disagree, and is reported.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import httpx

from . import repairs as R
from .gateway import Gateway, content_sha


def _usable(request: dict, status: int, body) -> bool:
    if status != 200 or not isinstance(body, dict) or not body.get("choices"):
        return False
    return R.is_usable(request, body)[0]


def replay_trace(trace: dict, ledger_path: str) -> dict | None:
    """Replay one andal-arm trace. None if the trace predates recorded trails."""
    trail = trace.get("trail")
    cfg = trace.get("gateway")
    if not trail or not cfg or trace["ledger"].get("arm") != "andal":
        return None
    queues: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for t in trail:
        queues[(t["upstream"], t["model"])].append(t)

    def handler(req: httpx.Request) -> httpx.Response:
        base = str(req.url).rsplit("/chat/completions", 1)[0]
        model = json.loads(req.content).get("model")
        queue = queues.get((base, model))
        if not queue:
            return httpx.Response(599, text="replay: no recorded answer left for this upstream")
        t = queue.pop(0)
        if t["status"] == 599:
            raise httpx.ConnectError(t["text"] or "recorded network failure")
        if t["body"] is not None:
            return httpx.Response(t["status"], json=t["body"])
        return httpx.Response(t["status"], text=t["text"])

    config = json.loads(json.dumps(cfg))
    config.update(ledger=ledger_path, retry_sleep=False, trace_dir="")
    for up in config["upstreams"].values():
        up.setdefault("api_key", "replay")
    gw = Gateway(config, transport=httpx.MockTransport(handler))
    hedged = any(t.get("hedge") == "backup" for t in trail)
    won = [t["alias"] for t in trail if t.get("won")]
    gw.replay_hedges = [won[0] if won else "*"] if hedged else []  # one hedge per call: the first attempt
    reps = trace["ledger"].get("repairs", [])
    if "retry_budget_exhausted" in reps:  # the live call stopped retrying here: so does the replay
        gw.replay_budget = sum(r.startswith("retry:") and r not in ("retry:upstream_tool_contract",
                                                                    "retry:upstream_tool_validation_400")
                               for r in reps)
    # a suppressed hedge left no backup in the trail, so replay_hedges is [] and only the primary runs
    gw.replay_cooled = {r.split(":", 1)[1] for r in trace["ledger"].get("repairs", []) if r.startswith("cooldown_skip:")}
    out, _ = gw.complete(trace["request"])
    first = next(t for t in trail if t.get("hedge") != "backup")  # the primary's first reply
    return {
        "id": trace["ledger"]["id"],
        "alias": trace["ledger"]["alias"],
        "raw_usable": _usable(trace["request"], first["status"], first["body"]),
        "andal_usable": _usable(trace["request"], out.status, out.body),
        "matches": content_sha(out.body) == trace["ledger"].get("delivered_sha"),
        "repairs": out.repairs,
    }


def replay_dir(trace_dir: str | Path, ledger_path: str = "runs/replay-ledger.jsonl") -> list[dict]:
    rows = []
    for f in sorted(Path(trace_dir).glob("*.json")):
        row = replay_trace(json.loads(f.read_text(encoding="utf-8")), ledger_path)
        if row:
            rows.append(row)
    return rows


def render(rows: list[dict]) -> str:
    n = len(rows)
    if not n:
        return "No replayable traces (traces need the `trail` field, written by andal >= 0.2).\n"
    raw = sum(r["raw_usable"] for r in rows)
    andal = sum(r["andal_usable"] for r in rows)
    same = sum(r["matches"] for r in rows)
    lines = ["# Andal offline replay", "",
             f"Recorded upstream answers replayed through the gateway, no network: {n} calls.", "",
             "| | usable answers |", "|---|---|",
             f"| first upstream reply as-is (what the agent gets without Andal) | {raw}/{n} ({raw / n:.0%}) |",
             f"| Andal, same recorded replies | {andal}/{n} ({andal / n:.0%}) |", "",
             f"Replayed answer identical to the one delivered live: {same}/{n}.", ""]
    rescued = [r for r in rows if r["andal_usable"] and not r["raw_usable"]]
    if rescued:
        lines += ["## Calls Andal rescued", "", "| call | model | what the gateway did |", "|---|---|---|"]
        lines += [f"| {r['id']} | {r['alias']} | {', '.join(r['repairs'])} |" for r in rescued]
    diverged = [r for r in rows if not r["matches"]]
    if diverged:
        lines += ["", "## Diverged (code and trace disagree)", ""] + [f"- {r['id']} ({r['alias']})" for r in diverged]
    return "\n".join(lines) + "\n"
