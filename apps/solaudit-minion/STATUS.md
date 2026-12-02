# Status — SolAuditMinion

- **Current Version:** `v0.1.0`
- **Status:** Active (Cortensor Hackathon #5 Submission)
- **OpenMinion SDK:** Pinned to `openminion==0.1.24`
- **Maintainer:** `@ngominhtam1998`
- **Standalone Repo:** https://github.com/ngominhtam1998/solaudit-minion
- **Demo Video (1080p):** https://github.com/ngominhtam1998/solaudit-minion/releases/download/v0.1.0/solaudit_minion_demo_1080p.mp4

## Verified Capabilities
- Deterministic Solidity static detector (`SOL-AC-01`, `SOL-REENT-01`, `SOL-TXORIGIN-01`, `SOL-RET-01`, `SOL-PREC-01`) and unified revision diffing.
- Full OpenMinion `0.1.24` workflow (`APIRuntime`, `Agent`, `@tool`, `forced_tools`, `subagent()`, `output_type=AuditVerdict`, `PolicyCtl` + `SolAuditApprovalGate`, `MemoryBundle`, `submit_turn()` streaming).
- **Live `$0` OpenRouter Verification (`examples/live_openrouter/`):** Executed live against `nvidia/nemotron-3.5-lightning:free` (`HTTP 200`, `coordinator_run_state=completed`, `grounding.passed=true` with 7 verified / 0 rejected findings, `DENY` + `ALLOW_ONCE` + single-use replay rejection verified via real OpenRouter tool-call IDs, `12` live `TurnChunk` stream events, and persisted `MemoryBundle`) plus verified live `4,956`-char Pydantic `AuditVerdict` synthesis on `nvidia/nemotron-3-ultra-550b-a55b:free`.
- **Deterministic Offline Verification (`examples/offline_demo/`):** Full `v1 -> v2` Remediation Delta (`4 FIXED, 1 PERSISTING, 0 NEW`), all 4 policy matrix gates verified, `errors=[]`.
- **Automated Tests (`pytest -v`):** `14/14` passing (`24.43s`) across unit, real loopback E2E, and OpenMinion `0.1.24` bug reproduction proofs.
- **`openminion doctor`:** `OK (ok=20 warn=6 fail=0, critical=0)` with zero inline secrets (`examples/openminion_doctor.txt`).

## Upstream `openminion/openminion` Contributions
- **Issue [#917](https://github.com/openminion/openminion/issues/917) → PR [#920](https://github.com/openminion/openminion/pull/920):** Independently reproduced and assigned to `@ngominhtam1998` by `@wireindevice`. Merge-ready fix for `CortensorProvider` (`150 passed + 36 subtests`; `CortensorProvider.complete` ratcheted `169 → 153` LOC).
- **Issue [#918](https://github.com/openminion/openminion/issues/918) → PR [#919](https://github.com/openminion/openminion/pull/919):** Independently reproduced and assigned to `@ngominhtam1998` by `@wireindevice`. Merge-ready fix for `Agent.__init__` duplicate `@tool` / `Handoff` collisions (`129 passed`).
- **Private Security Advisory `GHSA-jm47-pq7f-v8f9`:** Responsibly disclosed `PolicyCtl` grant expiry offset bypass privately under `SECURITY.md`.

## Known Issues & Roadmap
- **Known issue (upstream OpenRouter free tier):** `google/gemma-4-31b-it:free` and `google/gemma-4-26b-a4b-it:free` experience intermittent upstream `HTTP 429` rate limits, `particle-ai/particle-1:free` was moved to paid-only (`HTTP 404`), and OpenRouter enforces a `50`-request/day free-model cap (which OpenMinion's multi-call turn loop exhausts quickly across multi-revision demos). Use `--provider offline` for deterministic zero-key verification, `nvidia/nemotron-3.5-lightning:free` / `nvidia/nemotron-3-ultra-550b-a55b:free` on OpenRouter, local `ollama`, or Cortensor Portal (`--provider cortensor`).
- **Roadmap (`v0.2.0`):** Optional Slither / Foundry `forge test` subprocess execution behind an explicit `POWER_USER` approval gate, multi-file Solidity repo clustering, and Cortensor Portal Gemma 4 benchmark suite once Portal access opens.
