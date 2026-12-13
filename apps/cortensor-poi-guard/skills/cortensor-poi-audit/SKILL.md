---
name: cortensor-poi-audit
description: Standard operating procedure for running Proof-of-Inference (PoI) multi-node consensus verification and release-gate audits on Cortensor sessions using OpenMinion 0.1 SDK.
version: 0.1.0
tags:
  - cortensor
  - openminion
  - proof-of-inference
  - release-guard
---

# Cortensor Proof-of-Inference (PoI) Audit Skill

Use this skill whenever verifying whether an LLM-powered release, migration review, or
inference prompt produces consistent, high-integrity answers across decentralized
Cortensor miner sessions.

## Workflow Steps

1. **Multi-Session Probe (`READ_ONLY`)**
   - Invoke `probe_cortensor_sessions` across at least 3 Cortensor session IDs.
   - Capture raw outputs, token usage, latency (ms), off-chain URN retry attempts, and
     session-pool failover events directly from OpenMinion's `CortensorProvider`.

2. **PoI Consensus Scoring (`READ_ONLY`)**
   - Invoke `score_consensus_quorum` to compute pairwise lexical Jaccard, bigram cosine,
     and structured JSON field agreement.
   - Flag any node whose mean peer agreement drops below `0.60` (or trails the peer
     cluster by >= `0.25`) as a Byzantine / drifting outlier.

3. **Forensic Subagent Delegation (`Handoff` -> `subagent`)**
   - Whenever an outlier is detected, quorum fails, P95 latency breaches `200ms`, or
     off-chain URN retries occur, delegate analysis via `transfer_to_forensic_auditor`.

4. **Memory Persistence (`WRITE_SAFE`)**
   - Call `record_verification_memory` to commit the decision and score into an
     OpenMinion `MemoryBundle` for historical drift tracking.

5. **Release Gate Promotion (`dangerous=True`)**
   - Call `promote_release_gate`. OpenMinion's `action_policy` routes confirmation to
     `approval_callback`, which MUST deny promotion whenever quorum failed, outliers
     exist, or SLA latency breached.

## Decision Policy

- `APPROVE_RELEASE`: Quorum passed, 0 outliers, P95 latency <= 200ms, operator approved.
- `HOLD_FOR_REVIEW`: Quorum passed semantically, but P95 latency > 200ms or operator withheld approval.
- `BLOCK_RELEASE`: Quorum failed or >= 1 Byzantine/drifting miner detected.
