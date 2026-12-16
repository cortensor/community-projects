# Probe Matrix — adversarial validation of the OpenMinion blocks CareRelay uses

CareRelay's design bets the family handoff on three OpenMinion 0.1.26
building blocks: the `@tool` permission model, `forced_tools`, and the
`AgentRunResult` metadata contract. Before trusting them we probed each block
with deterministic, offline, reproducible probes. Every probe is a short script
against the stock PyPI package (no model server needed unless noted); the
results below were measured on 0.1.26, Python 3.12.

Findings were filed upstream rather than worked around where the behavior is
an SDK defect; the table links each upstream report. Where the behavior is by
design, CareRelay's defense lives in application code (see `evaluate_result`).

| # | Block probed | Probe | Observed on 0.1.26 | Verdict | Upstream |
|---|---|---|---|---|---|
| P1 | `AgentRunResult` contract | Parse `tool_results` metadata after a tool dispatch | Evidence exists but undocumented; no typed accessor | Fixed by our fix attempt | [#1095](https://github.com/openminion/openminion/issues/1095) / [PR #1096](https://github.com/openminion/openminion/pull/1096) |
| P2 | `forced_tools` | `Agent(tools=[lookup], forced_tools=["looup"])` (one-char typo) | Accepted at construction; run completes; tool-activity metadata **byte-identical** to not setting `forced_tools` at all | SDK defect | [#1104](https://github.com/openminion/openminion/issues/1104) / [PR #1128](https://github.com/openminion/openminion/pull/1128) |
| P3 | `forced_tools` | Valid forced name under echo brain | Turn completes with 0 tool calls; same metadata as above | Documented gap (#724/#909/#934 cover enforcement; ours adds the missing-validation angle) | [#1104](https://github.com/openminion/openminion/issues/1104) |
| P4 | `@tool` scope model | `min_scope="READ_ONLYY"` (casing-correct typo) | Accepted silently; risk class falls through to **write/unknown reversibility** — the author's read-only intent is replaced without a warning | SDK defect | [#1105](https://github.com/openminion/openminion/issues/1105) / [PR #1127](https://github.com/openminion/openminion/pull/1127) |
| P5 | `@tool` scope model | `min_scope="read_only"`, `""`, `None` | Normalized to READ_ONLY (case-insensitive) — so the failure is typo-specific, not case-specific | Asymmetric normalization; part of #1105 | [#1105](https://github.com/openminion/openminion/issues/1105) / [PR #1127](https://github.com/openminion/openminion/pull/1127) |
| P6 | `@tool` description | Tool without a docstring | Auto-generated description ("No a string." style) reaches the model schema | By design (name/annotation inference), acceptable | — |
| P7 | Config errors | Missing config path / malformed JSON / unknown provider | All three raise clear, specific errors (`ConfigManagerError`, `ConfigError`, `ProviderError`) | Good behavior — worth keeping | — |
| P8 | `Agent` construction | Duplicate tool, invalid tool name (`"bad name!"`), shadowing a builtin name | All accepted silently at construction | Rough edge; not blocking CareRelay, not filed (would duplicate #931-class reports) | — |

## How the findings changed CareRelay

- **P1** became Finding 3 in [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md):
  CareRelay reads the metadata keys today and migrates to the typed fields once
  #1096 ships.
- **P2/P3** justified the metadata cross-check in `evaluate_result`: a completed
  turn proves nothing, so the app cross-checks `tool_execution_count` /
  `tool_verified` against the tool invocation recorded in the app closure.
- **P4/P5** validated the decision to declare `min_scope="READ_ONLY",
  idempotent=True` with an exact-case literal and to pin it in a test.

## Reproducing the probes

Each probe is self-contained; the skeleton (P2, offline, echo provider):

```python
import json, tempfile
from pathlib import Path
from openminion.api.runtime import APIRuntime
from openminion.api.agent import Agent
from openminion import tool

tmp = Path(tempfile.mkdtemp())
(tmp / "agents.json").write_text(json.dumps({
    "agents": {"a": {"provider": "echo", "default_channel": "console"}},
    "default_agent": "a",
    "providers": {"echo": {"model": "echo-1"}},
}))

@tool(min_scope="READ_ONLY", idempotent=True)
def lookup(day: str) -> str:
    """Lookup."""
    return f"lookup:{day}"

runtime = APIRuntime.from_config_path(str(tmp / "agents.json"),
                                      home_root=tmp/"h", data_root=tmp/"r",
                                      logging_mode="interactive")
with Agent(runtime=runtime, tools=[lookup], forced_tools=["looup"]) as agent:
    result = agent.run("hi", timeout_seconds=30)
print(result.run_state, result.metadata.get("tool_calls_count"))
# completed 0   <- identical to not setting forced_tools at all
```

P4/P5 call `derive_tool_risk_spec` directly; full snippets are in
[#1105](https://github.com/openminion/openminion/issues/1105).
