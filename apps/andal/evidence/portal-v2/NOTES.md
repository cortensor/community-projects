# Portal oss-20b with failover and hedging (v0.2 gateway), 2026-12-18 21:09–21:39 UTC+7

One task (`tool_single`), 1800 s turn budget, `hedge_after_seconds: 90`, fallbacks `portal/oss-20b → portal/qwen → portal/gemma4`.
At 21:23 all three Portal models returned `503 router_capacity_full` at once, and both arms timed out. We stopped the run after
this task and moved the bench to `portal/gemma4` (`evidence/portal-gemma4/`).

What this run shows, despite the timeouts:

- **Live failover and hedging.** In call `ce0aed534b28`, `oss-20b` timed out, so the hedge started `qwen`, which also timed out. The gateway then
  failed over through `qwen → gemma4 → oss-20b → qwen`. Each hop is recorded in `trail`.
- **Live Portal tool-contract rescue.** In call `7551f2e3e153`, there were two `model_tool_contract_violation` responses. The gateway
  emulated the forced tool and then rebuilt the call from content.
- **Offline replay.** `andal replay evidence/portal-v2/traces` reproduces both answers byte for byte (content hash) without
  network. See `REPLAY.md`. CI runs this on every push.
- The ledger hash chain is anchored in `evidence/ANCHORS.md`.
