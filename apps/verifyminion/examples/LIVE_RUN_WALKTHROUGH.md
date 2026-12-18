# Live Model-Backed Run Walkthrough (`2026-12-18`)

Executed via:
```bash
python -m verifyminion demo --live --save-evidence examples/live-model-run-2026-12-18.json
```

1. **`APIRuntime` Bootstrap**: Initialized SQLite state, Alembic migrations, and SophiaGraph memory store under workspace `.om_runtime/`.
2. **Primary `Agent` Turn (`run_id=7d3d08cb56ce4afa8b27038b5d9bd89b`)**:
   - Forced Tool #1 (`fanout_cortensor_miners`, `READ_ONLY`): Queried 3 models on `cortensor-verifiable-router.hoaicoder0503.workers.dev/api/miners/fanout` (`@cf/meta/llama-3.1-8b-instruct-fast`, `@cf/meta/llama-3.3-70b-instruct-fp8-fast`, plus Byzantine fault injection on `cortensor-miner-03`). Computed `quorum_count=2/3`, `outliers_isolated=["cortensor-miner-03"]`, `epistemic_divergence_jsd=0.6914`, and Merkle root `a00bb793b935a6555f1890c4bb674af170fdc8e6f9598383633939eef66e9afd`.
   - Forced Tool #2 (`validate_tool_ast`, `READ_ONLY`): Verified `settle_cor_escrow` via `ast.parse` -> `ast_sha256=8da0016a365c03dc18ab92e7bba6e048099beb152a1c677224e4d6f8e63a4c85`.
   - Forced Tool #3 (`emit_x402_settlement_receipt`, `WRITE_SAFE`): Triggered `approval_callback` (`approval_id=call_tum2382i`, `approved=True`) and wrote `poi_receipt_latest.json`.
3. **Bounded `subagent()` Forensics (`run_id=c48f80577bae42af986442f5d596b8bc`)**:
   - Because `outliers_isolated` was non-empty and `JSD >= 0.25`, `VerifyMinion` spawned `byzantine_forensics_worker` (`context_id=subagent-04aa5d162772`) with isolated transcript (`parent_transcript_inherited=False`) and `tool_allowlist=["inspect_byzantine_outliers"]`.
4. **Cryptographic `x402` Replay Verification**:
   - `verify_x402_receipt` confirmed `merkle_root_match=True`, `canonical_sha256_match=True`, `winner_commitment_match=True` (`receipt_sha256=4977a8f7f2f6366d06481fd88244903bb0134e8de1968c206182e5c8f931fd83`).
