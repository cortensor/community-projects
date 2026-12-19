"""Offline chaos run: how many calls reach the agent when a share of upstream attempts fail
the way Portal failed (router_capacity 503, tool-contract 502, timeout). No network, no keys.

    python scripts/chaos_sim.py          # prints a markdown table
    python scripts/chaos_sim.py --slow   # silence instead of errors: delayed attempts vs hedging
"""
import sys
import tempfile
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from andal import gateway as G  # noqa: E402
from andal.report import ci  # noqa: E402

SLOW = "--slow" in sys.argv
if not SLOW:
    G.time.sleep = lambda s: None  # backoff waits are irrelevant offline (--slow needs the real delay)
OK = {"choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}]}
N = 400


def run(rate: float, alias: str) -> int:
    with tempfile.TemporaryDirectory() as d:
        cfg = G.load_config(None)
        cfg.update(ledger=str(Path(d) / "l.jsonl"), chaos=rate, chaos_seed=7)
        gw = G.Gateway(cfg, transport=httpx.MockTransport(lambda r: httpx.Response(200, json=OK)))
        req = {"model": alias, "messages": [{"role": "user", "content": "x"}], "max_tokens": 64}
        return sum(gw.complete(dict(req))[0].status == 200 for _ in range(N))


# --slow, time scaled 1:400: a 0.4 s delay stands for Portal's ~160 s cold start, the 0.3 s deadline for a
# 120 s per-call agent timeout, the 0.05 s hedge for 20 s. Two Portal aliases, mock upstream, real threads.
DELAY, DEADLINE, HEDGE, NS = 0.4, 0.3, 0.05, 200


def run_slow(rate: float, alias: str) -> tuple[int, float]:
    with tempfile.TemporaryDirectory() as d:
        cfg = G.load_config(None)
        cfg.update(ledger=str(Path(d) / "l.jsonl"), retry_sleep=False, hedge_after_seconds=HEDGE,
                   chaos_slow=rate, chaos_slow_seconds=DELAY, chaos_seed=7)
        cfg["upstreams"]["portal"]["api_key"] = "k"
        gw = G.Gateway(cfg, transport=httpx.MockTransport(lambda r: httpx.Response(200, json=OK)))
        req = {"model": alias, "messages": [{"role": "user", "content": "x"}], "max_tokens": 64}
        lat = []
        for _ in range(NS):
            t0 = G.time.monotonic()
            ok = gw.complete(dict(req))[0].status == 200
            lat.append(G.time.monotonic() - t0 if ok else float("inf"))
        lat.sort()
        return sum(x <= DEADLINE for x in lat), lat[int(0.95 * NS)]


if SLOW:
    print(f"| delayed attempts | raw: answered before the deadline (of {NS}) | with Andal (hedging) | p95 latency, raw -> Andal (scaled s) |\n|---|---|---|---|")
    for rate in (0.1, 0.3, 0.5):
        (raw, p_raw), (an, p_an) = run_slow(rate, "raw/portal/oss-20b"), run_slow(rate, "portal/oss-20b")
        print(f"| {rate:.0%} | {raw} {ci(raw, NS)} | {an} {ci(an, NS)} | {p_raw:.2f} -> {p_an:.2f} |")
    sys.exit()

print(f"| injected fault rate | raw: calls delivered (of {N}) | with Andal |\n|---|---|---|")
for rate in (0.1, 0.3, 0.5, 0.7):
    raw, an = run(rate, "raw/gpt-oss-20b"), run(rate, "gpt-oss-20b")
    print(f"| {rate:.0%} | {raw} {ci(raw, N)} | {an} {ci(an, N)} |")
