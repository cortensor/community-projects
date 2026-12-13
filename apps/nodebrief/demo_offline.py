"""Run NodeBrief's deterministic path without a model, for the demo recording."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))
import nodebrief_core as nb  # noqa: E402

metrics = Path(__file__).parent / "fixtures" / "node-metrics.json"
nb.bind_export(str(metrics))

print("$ python -m nodebrief_core --metrics fixtures/node-metrics.json")
print("[1] windows in the export")
print(json.dumps(nb.list_windows(str(metrics)), indent=2))

print("\n[2] node_report tool result (computed, never guessed)")
report = json.loads(nb.node_report())
print(json.dumps({"observed_at": report["observed_at"], "current": report["current"], "comparison": report["comparison"]}, indent=2))

brief = nb.Brief(
    headline="Error rate rose fivefold and p95 latency crossed two seconds in the newest window.",
    verdict="incident",
    evidence=[
        nb.Evidence(metric="error_rate_pct", value=5.5, window="2026-12-12"),
        nb.Evidence(metric="latency_p95_ms", value=2077.7, window="2026-12-12"),
        nb.Evidence(metric="error_rate_pct", value=1.0, window="2026-12-11"),
        nb.Evidence(metric="latency_p95_ms", value=1314.3, window="2026-12-11"),
    ],
    findings=[
        "model_unavailable is now the most frequent error code",
        "the previous window was inside both thresholds",
    ],
    actions=["page the router owner", "check model_unavailable at the inference gateway"],
)
print("\n[3] brief returned by the agent")
print(brief.model_dump_json(indent=2))

facts = nb.computed_facts(str(metrics), [w["window"] for w in json.loads(nb.list_metric_windows())])
print("\n[4] reconciliation gate")
print(json.dumps(nb.check(brief, facts), indent=2))

bad = brief.model_copy(deep=True)
bad.evidence[0].value = 7.5
print("\n[5] the same brief with one invented number")
print(json.dumps(nb.check(bad, facts), indent=2))
print("\n[6] exit code 2 would stop the save. Nothing reaches the operator unverified.")
