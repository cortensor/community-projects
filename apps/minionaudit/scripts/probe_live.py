"""Live verification probe for MinionAudit (GitHub openminion/openminion + PoI + Guardrails)."""

from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.cortensor_router import simulate_cortensor_session
from src.openminion_trace import audit_openminion_trace, get_trace_preset, handle_mcp_request


def main() -> int:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(
        "https://api.github.com/repos/openminion/openminion",
        headers={"User-Agent": "MinionAudit/1.0"},
    )
    with opener.open(req, timeout=10) as r:
        repo = json.loads(r.read().decode("utf-8"))

    safe_res = audit_openminion_trace(get_trace_preset("safe_eval"))
    inj_res = audit_openminion_trace(get_trace_preset("injection_loop"))
    poi_res = simulate_cortensor_session(miner_count=6, byzantine_rate_pct=33, similarity_threshold=0.65)
    mcp_tools = handle_mcp_request({"id": 1, "method": "tools/list", "params": {}})

    if safe_res["verdict"] != "SAFE_VERIFIED" or inj_res["verdict"] != "QUARANTINED":
        print("FAIL: Guardrail audit verdict mismatch", file=sys.stderr)
        return 1
    if poi_res["slashed_count"] < 1:
        print("FAIL: Byzantine PoI miner was not flagged", file=sys.stderr)
        return 1

    print(
        f"OPENMINION_REPO OK repo={repo.get('full_name')} stars={repo.get('stargazers_count')} "
        f"branch={repo.get('default_branch')}"
    )
    print(f"TRACE_SAFE verdict={safe_res['verdict']} score={safe_res['trust_score']} receipt={safe_res['receipt_sha256'][:18]}...")
    print(f"TRACE_INJ verdict={inj_res['verdict']} score={inj_res['trust_score']} findings={len(inj_res['findings'])}")
    print(
        f"CORTENSOR_POI confidence={poi_res['poi_confidence_score']}% "
        f"slashed={poi_res['slashed_count']}/{poi_res['miner_count']} winner={poi_res['consensus_miner_id']}"
    )
    print(f"MCP_TOOLS count={len(mcp_tools['result']['tools'])}")
    print("LIVE PROBE PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
