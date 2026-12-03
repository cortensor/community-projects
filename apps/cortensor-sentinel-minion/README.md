# CortensorSentinel (`cortensor-sentinel-minion`)

**Autonomous Cortensor Router & Web3 RPC Incident Triage Agent built on the `OpenMinion 0.1.25` Python SDK**

- **Live Zero-Install Interactive Dashboard**: https://yufulove.github.io/cortensor-sentinel-minion/
- **Upstream OpenMinion Bug Report**: [openminion/openminion#973](https://github.com/openminion/openminion/issues/973)
- **Upstream OpenMinion Fix PR (`base: dev`)**: [openminion/openminion#974](https://github.com/openminion/openminion/pull/974)
- **SDK Building Blocks Tested**: [docs/BUILDING_BLOCKS_TESTED.md](docs/BUILDING_BLOCKS_TESTED.md)
- **What We Learned**: [docs/WHAT_WE_LEARNED.md](docs/WHAT_WE_LEARNED.md)

---

## What It Does

`CortensorSentinel` monitors Cortensor inference routers and EVM RPC endpoints (such as Arbitrum Sepolia `421614` and Base Sepolia `84532`), turning raw endpoint checks into cryptographically hashed (`SHA-256`) incident verdicts and human-approved failover plans in one repeatable workflow:

1. **Live Telemetry & SHA-256 Provenance (`@tool(min_scope="READ_ONLY", idempotent=True)`)**: Probes JSON-RPC (`eth_blockNumber`, `eth_chainId`) and Cortensor Router (`/v1/models`) endpoints, computing canonical SHA-256 digests over every observation and persisting them in SQLite (`SentinelStore`).
2. **Human-Approval-Gated Failover (`@tool(dangerous=True)` + `approval_callback`)**: When a `CRITICAL` outage or chain-ID mismatch is detected, OpenMinion's `PolicyCtl` classifies `stage_failover_plan` as `destructive` risk and pauses for operator approval via `approval_callback` before writing `artifacts/failover-<id>.json`.
3. **Bounded Independent Audit (`subagent()`)**: Spawns `subagent(coordinator, name="remediation_auditor", timeout_seconds=60)` with isolated transcript and zero implicit memory writes to review the sweep and failover posture.
4. **Persistent Session Follow-Up (`stable_session_id`)**: Answers operator follow-up questions over the same SHA-256-derived OpenMinion `session_id` backed by SQLite history.
5. **6-Probe OpenMinion `0.1.25` Verification Suite (`probes/run_probes.py`)**: Exercises `@tool` exposure cleanup, `output_type` prose-wrapped JSON extraction, `subagent()` isolation, `PolicyCtl` destructive risk scoping, session overrides, and reproduces upstream bug `#973`.

---

## Quickstart

```bash
pip install -e ".[dev]"

# 1. Run deterministic unit tests + 6 OpenMinion SDK probes
PYTHONPATH="src:." pytest -q

# 2. Run one-command live model-backed triage + subagent audit + follow-up Q&A
#    (Uses configs/agents.local-gguf.json by default, or pass --config configs/agents.cortensor-portal.json)
PYTHONPATH="src:." python demo.py

# 3. Launch local FastAPI + Interactive Web Workbench on http://127.0.0.1:8088
PYTHONPATH="src:." uvicorn cortensor_sentinel.server:app --port 8088
```

### Switching to Cortensor Portal or Router

`CortensorSentinel` keeps application code 100% provider-neutral:

```bash
export CORTENSOR_API_KEY="your-cortensor-key"
PYTHONPATH="src:." python demo.py --config configs/agents.cortensor-portal.json --agent sentinel
```

---

## Repository Layout

- `src/cortensor_sentinel/` — `SentinelOrchestrator`, `@openminion.tool` definitions, SQLite `SentinelStore`, Pydantic schemas, and FastAPI server
- `probes/run_probes.py` — 6-probe `openminion==0.1.25` verification harness
- `configs/` — Provider-neutral OpenMinion `agents.json` presets (`local-gguf` & `cortensor-portal`)
- `web/` — Interactive TailwindCSS reliability workbench + recorded telemetry bundle
- `docs/` — `BUILDING_BLOCKS_TESTED.md`, `WHAT_WE_LEARNED.md`, and recorded 1080p walkthrough video
- `tests/` — Deterministic `pytest` unit and SDK integration tests

## License

MIT License — see [LICENSE](LICENSE).
