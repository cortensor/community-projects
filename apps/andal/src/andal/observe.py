"""Ledger views for operators: a live terminal summary and an OpenTelemetry export.

``andal top`` tails the ledger and redraws a per-model summary (calls, delivered, latency,
repairs, failovers). ``andal otel`` writes the ledger as OTLP/JSON spans using the
OpenTelemetry GenAI semantic conventions, so the same evidence opens in Jaeger, Tempo,
Langfuse or any OTLP-compatible backend. Each upstream attempt becomes a child span.
"""

from __future__ import annotations

import hashlib
import json
import statistics
import time
from collections import Counter, defaultdict
from pathlib import Path


def _lines(path: str | Path) -> list[dict]:
    p = Path(path)
    if not p.exists():
        return []
    out = []
    for raw in p.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(raw))
        except ValueError:
            continue  # a line being written right now
    return out


def summary(lines: list[dict], last: int = 8) -> str:
    by = defaultdict(list)
    for line in lines:
        by[line["alias"]].append(line)
    rows = [f"{'model':<24} {'calls':>5} {'200':>5} {'p50 s':>7} {'p95 s':>7}  repairs (top 3)"]
    for alias, ls in sorted(by.items()):
        lat = sorted(x["latency_ms"] / 1000 for x in ls)
        reps = Counter(r.split(":")[0] if r.startswith(("failover", "cooldown_skip", "consensus")) else r
                       for x in ls for r in x["repairs"])
        top = ", ".join(f"{k} x{v}" for k, v in reps.most_common(3)) or "-"
        rows.append(f"{alias:<24} {len(ls):>5} {sum(x['status'] == 200 for x in ls):>5} "
                    f"{statistics.median(lat):>7.1f} {lat[min(len(lat) - 1, int(len(lat) * .95))]:>7.1f}  {top}")
    rows += ["", "recent:"]
    for x in lines[-last:]:
        rows.append(f"  {x['ts'][11:]} {x['alias']:<22} {x['status']} {x['latency_ms'] / 1000:>6.1f}s "
                    f"served_by={x.get('served_by') or x['alias']} {','.join(x['repairs'][:3])}")
    return "\n".join(rows)


def top(ledger: str | Path, interval: float = 2.0, once: bool = False) -> None:
    while True:
        text = summary(_lines(ledger))
        if once:
            print(text)
            return
        print("\x1b[2J\x1b[H" + f"andal top  {ledger}  {time.strftime('%H:%M:%S')}\n\n" + text, flush=True)
        time.sleep(interval)


def _hex(seed: str, n: int) -> str:
    return hashlib.sha256(seed.encode()).hexdigest()[:n]


def _attr(key: str, value) -> dict:
    if isinstance(value, bool):
        return {"key": key, "value": {"boolValue": value}}
    if isinstance(value, int):
        return {"key": key, "value": {"intValue": str(value)}}
    if isinstance(value, list):
        return {"key": key, "value": {"arrayValue": {"values": [{"stringValue": str(v)} for v in value]}}}
    return {"key": key, "value": {"stringValue": str(value)}}


def otel(lines: list[dict]) -> dict:
    """OTLP/JSON (resourceSpans) with gen_ai.* attributes. Deterministic ids from ledger ids."""
    spans = []
    for x in lines:
        trace_id, span_id = _hex(x["id"], 32), _hex(x["id"] + "/call", 16)
        end = int(x["t"] * 1e9)
        start = end - int(x["latency_ms"] * 1e6)
        attrs = [_attr("gen_ai.operation.name", "chat"), _attr("gen_ai.request.model", x["alias"]),
                 _attr("gen_ai.response.model", x.get("served_by") or x["alias"]),
                 _attr("http.response.status_code", x["status"]), _attr("andal.arm", x["arm"]),
                 _attr("andal.attempts", x["attempts"]), _attr("andal.repairs", x["repairs"]),
                 _attr("andal.ledger_hash", x.get("hash", ""))]
        if x.get("prompt_tokens") is not None:
            attrs.append(_attr("gen_ai.usage.input_tokens", x["prompt_tokens"]))
        if x.get("completion_tokens") is not None:
            attrs.append(_attr("gen_ai.usage.output_tokens", x["completion_tokens"]))
        spans.append({"traceId": trace_id, "spanId": span_id, "name": f"chat {x['alias']}", "kind": 3,
                      "startTimeUnixNano": str(start), "endTimeUnixNano": str(end), "attributes": attrs,
                      "status": {"code": 1 if x["status"] == 200 else 2}})
        t = start  # attempts are laid out back to back; hedged attempts overlap in reality
        for i, (alias, status, ms) in enumerate(x.get("trail") or []):
            spans.append({"traceId": trace_id, "spanId": _hex(f"{x['id']}/{i}", 16), "parentSpanId": span_id,
                          "name": f"upstream {alias}", "kind": 3, "startTimeUnixNano": str(t),
                          "endTimeUnixNano": str(t + int(ms * 1e6)),
                          "attributes": [_attr("gen_ai.request.model", alias),
                                         _attr("http.response.status_code", status)],
                          "status": {"code": 1 if status == 200 else 2}})
            t += int(ms * 1e6)
    return {"resourceSpans": [{"resource": {"attributes": [_attr("service.name", "andal-gateway")]},
                               "scopeSpans": [{"scope": {"name": "andal"}, "spans": spans}]}]}
