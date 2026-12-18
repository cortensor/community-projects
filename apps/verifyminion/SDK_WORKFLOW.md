# OpenMinion 0.1.27 SDK Workflow in `VerifyMinion`

```text
User / Buyer Agent Task Prompt
        |
        v
+-------------------------------------------------------------------+
| OpenMinion 0.1.27 APIRuntime (SQLite + SophiaGraph + ActionPolicy)|
|  Agent(name="verify_minion", provider="cortensor",                |
|        forced_tools=["fanout_cortensor_miners",                   |
|                      "validate_tool_ast",                         |
|                      "emit_x402_settlement_receipt"])             |
+-------+---------------------------+-------------------------------+
        |                           |
        | 1. READ_ONLY @tool        | 2. READ_ONLY @tool
        v                           v
+-------------------------+  +--------------------------------------+
| fanout_cortensor_miners |  | validate_tool_ast (Python ast.parse) |
|  - Session 101: Llama3.1|  |  - Blocks dunder / eval / exec / OS  |
|  - Session 102: Llama3.3|  |  - Enforces tool & key schema bounds |
|  - Session 103: Llama3.2|  |  - Produces canonical ast_sha256     |
|  - Computes JSD & Merkle|  +--------------------------------------+
+-----------+-------------+
            |
            +-- If outliers_isolated or JSD >= 0.25:
            |     +--> subagent(router_agent, name="byzantine_forensics_worker",
            |                   tools=[inspect_byzantine_outliers], timeout_seconds=30)
            |
            v 3. WRITE_SAFE @tool + approval_callback(tool_name, args, approval_id)
+-------------------------------------------------------------------+
| emit_x402_settlement_receipt -> out/poi_receipt_latest.json       |
|  - Domain-separated SHA-256 Merkle root of miner commitments      |
|  - RFC-8785 canonical JSON digest + X-Cortensor-PoI-Receipt header|
|  - Offline CLI & Cloudflare Edge cryptographic replay verifier    |
+-------------------------------------------------------------------+
```

## Live Run Evidence (`examples/live-model-run-2026-12-18.json`)
- **Primary `Agent` Run ID**: `7d3d08cb56ce4afa8b27038b5d9bd89b` (`run_state="completed"`, `llm_calls=10`, `tool_calls=3`, `tool_errors=0`)
- **Forensic `subagent()` Run ID**: `c48f80577bae42af986442f5d596b8bc` (`context_id="subagent-04aa5d162772"`)
- **Write-Policy Approval ID**: `call_tum2382i` (`emit_x402_settlement_receipt` -> `approved=True`)
- **Quorum Verdict**: `2/3` live models agreed (`winner="cortensor-miner-02"`, `@cf/meta/llama-3.3-70b-instruct-fp8-fast`), Byzantine `cortensor-miner-03` isolated (`JSD=0.6914`)
- **Merkle Root**: `a00bb793b935a6555f1890c4bb674af170fdc8e6f9598383633939eef66e9afd`
- **Canonical `x402` Receipt SHA-256**: `4977a8f7f2f6366d06481fd88244903bb0134e8de1968c206182e5c8f931fd83` (`verified=True`)
