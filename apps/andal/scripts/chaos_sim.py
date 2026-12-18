"""Offline chaos run: how many calls reach the agent when a share of upstream attempts fail
the way Portal failed (router_capacity 503, tool-contract 502, timeout). No network, no keys.

    python scripts/chaos_sim.py      # prints a markdown table
"""
import sys
import tempfile
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from andal import gateway as G  # noqa: E402
from andal.report import ci  # noqa: E402

G.time.sleep = lambda s: None  # backoff waits are irrelevant offline
OK = {"choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}]}
N = 400


def run(rate: float, alias: str) -> int:
    with tempfile.TemporaryDirectory() as d:
        cfg = G.load_config(None)
        cfg.update(ledger=str(Path(d) / "l.jsonl"), chaos=rate, chaos_seed=7)
        gw = G.Gateway(cfg, transport=httpx.MockTransport(lambda r: httpx.Response(200, json=OK)))
        req = {"model": alias, "messages": [{"role": "user", "content": "x"}], "max_tokens": 64}
        return sum(gw.complete(dict(req))[0].status == 200 for _ in range(N))


print(f"| injected fault rate | raw: calls delivered (of {N}) | with Andal |\n|---|---|---|")
for rate in (0.1, 0.3, 0.5, 0.7):
    raw, an = run(rate, "raw/gpt-oss-20b"), run(rate, "gpt-oss-20b")
    print(f"| {rate:.0%} | {raw} {ci(raw, N)} | {an} {ci(an, N)} |")
