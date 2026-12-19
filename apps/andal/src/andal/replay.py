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
import sys
from collections import defaultdict
from pathlib import Path

import httpx

from . import repairs as R
from .gateway import PROFILE_KEYS, Gateway, content_sha, prune_models

# the most a replay will do whatever a trace asks: enough for every recorded call, never a hang
BOUNDS = {"max_retries": 10, "consensus_samples": 9, "hedge_after_seconds": 3600, "timeout_seconds": 3600,
          "max_tokens_floor": 1 << 20, "max_tokens_ceiling": 1 << 20}


def _bounded(src: dict, keys) -> dict:
    out = {}
    for k in keys:
        v = src.get(k)
        if isinstance(v, bool):
            out[k] = v
        elif isinstance(v, (int, float)) and k in BOUNDS:
            out[k] = type(v)(max(0, min(v, BOUNDS[k])))
    return out


REPLAY_KEYS = ("max_retries", "max_tokens_floor", "max_tokens_ceiling", "hedge_after_seconds", "timeout_seconds",
               "consensus_samples", "strict")


def _usable(request: dict, status: int, body) -> bool:
    if status != 200 or not isinstance(body, dict) or not body.get("choices"):
        return False
    return R.is_usable(request, body)[0]


def replay_trace(trace: dict, ledger_path: str, strict: bool = False) -> dict | None:
    """Replay one andal-arm trace. None if there is nothing to compare: the trace predates recorded
    trails, no upstream attempt was made (the quota guard refused the call), or only the hedge
    backup answered (the primary was still running when the call returned).

    ``strict`` replays a counterfactual: the same recorded answers under ``strict: true``. Where
    strict mode would have asked the model again and no recorded answer is left, the call is
    marked ``needs_sample`` (it might have passed on a new sample; we do not guess)."""
    trail = trace.get("trail")
    cfg = trace.get("gateway")
    if not cfg or trace["ledger"].get("arm") != "andal" or not any(t.get("hedge") != "backup" for t in trail or []):
        return None
    queues: dict[tuple[str, str], list[dict]] = defaultdict(list)
    ran_out = []
    for t in trail:
        queues[(t["upstream"], t["model"])].append(t)

    def handler(req: httpx.Request) -> httpx.Response:
        base = str(req.url).rsplit("/chat/completions", 1)[0]
        model = json.loads(req.content).get("model")
        queue = queues.get((base, model))
        if not queue:
            ran_out.append(model)
            return httpx.Response(599, text="replay: no recorded answer left for this upstream")
        t = queue.pop(0)
        if t["status"] == 599:
            raise httpx.ConnectError(t["text"] or "recorded network failure")
        if t["body"] is not None:
            return httpx.Response(t["status"], json=t["body"])
        return httpx.Response(t["status"], text=t["text"])

    # a trace is untrusted input (e.g. one attached to a pull request): take only the settings a replay
    # needs, bounded, so it cannot turn on chaos delays, loop for ever or point a model at nothing
    config = _bounded(cfg, REPLAY_KEYS)
    config["upstreams"] = cfg.get("upstreams") if isinstance(cfg.get("upstreams"), dict) else {}
    models = cfg.get("models") if isinstance(cfg.get("models"), dict) else {}
    # per-model profiles override the global knobs inside complete(), so they get the same bounds
    config["models"] = {a: {"upstream": str(m.get("upstream")), "model": str(m.get("model", "")),
                            "fallbacks": [f for f in m.get("fallbacks") or [] if isinstance(f, str)][:8],
                            **_bounded(m, PROFILE_KEYS)}
                        for a, m in models.items() if isinstance(m, dict)}
    config.update(ledger=ledger_path, retry_sleep=False, trace_dir="")
    if strict:
        config["strict"] = True
        for spec in (config.get("models") or {}).values():
            spec.pop("strict", None)
    # a trace is untrusted input (e.g. one attached to a pull request): nothing in it may choose which
    # secret the replay reads or route around the mock transport, so keep only each upstream's base_url
    config["upstreams"] = {n: {"base_url": str(up.get("base_url", "")), "api_key": "replay", "kind": "openai"}
                           for n, up in config["upstreams"].items() if isinstance(up, dict)}
    prune_models(config)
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
        "needs_sample": bool(ran_out) and not _usable(trace["request"], out.status, out.body),
        "lenient": [r for r in out.repairs if R.repair_class(r) == "lenient"],
    }


def replay_dir(trace_dir: str | Path, ledger_path: str = "runs/replay-ledger.jsonl", strict: bool = False) -> list[dict]:
    rows = []
    for f in sorted(Path(trace_dir).glob("*.json")):
        try:
            row = replay_trace(json.loads(f.read_text(encoding="utf-8")), ledger_path, strict)
        except (KeyError, TypeError, ValueError, AttributeError, StopIteration) as exc:  # one bad trace, not the run
            print(f"skipped {f.name}: malformed trace ({type(exc).__name__}: {exc})", file=sys.stderr)
            continue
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


def render_strict(default: list[dict], strict: list[dict]) -> str:
    """Same recorded answers, default profile vs strict: what does the fail-closed contract cost?"""
    n = len(default)
    if not n:
        return "No replayable traces.\n"
    by = {r["id"]: r for r in strict}
    raw = sum(r["raw_usable"] for r in default)
    d_ok = sum(r["andal_usable"] for r in default)
    s_ok = sum(by[r["id"]]["andal_usable"] for r in default)
    need = sum(by[r["id"]]["needs_sample"] for r in default)
    lines = ["# Strict vs default, replayed offline", "",
             f"{n} recorded calls through today's gateway, once with the default profile and once with `strict: true` "
             "(lossless and transport repairs only).", "",
             "| | usable answers |", "|---|---|",
             f"| first upstream reply as-is | {raw}/{n} |",
             f"| Andal, default | {d_ok}/{n} |",
             f"| Andal, strict | {s_ok}/{n} (+{need} that strict would have re-asked; no recorded answer to replay) |", "",
             "| call | model | default | strict | lenient repairs the default used |", "|---|---|---|---|---|"]
    for r in default:
        st = by[r["id"]]
        s_cell = "usable" if st["andal_usable"] else "needs a new sample" if st["needs_sample"] else "not usable"
        lines.append(f"| {r['id']} | {r['alias']} | {'usable' if r['andal_usable'] else 'not usable'} | {s_cell} | "
                     f"{', '.join(r['lenient']) or '-'} |")
    return "\n".join(lines) + "\n"

