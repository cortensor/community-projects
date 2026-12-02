# SolAuditMinion Pre-Triage Report — `CortensorStakingVault`

- **Risk Rating:** `REVIEW_REQUIRED`
- **Source File:** `CortensorStakingVault_v2_fixed.sol` (`106` lines, `sha256:64fca3c531ea2892`)
- **Solidity Pragma:** `^0.8.20`
- **Grounding Guard:** `PASS` (1 verified finding(s), 0 rejected)
- **Cross-Run Remediation Delta:** Since sha256:7c1880e9a893: 4 FIXED (SOL-AC-01, SOL-REENT-01, SOL-RET-01, SOL-TXORIGIN-01), 1 PERSISTING (SOL-PREC-01), 0 NEW (none).

## Executive Summary

Pre-triage of `CortensorStakingVault` identified 1 grounded finding(s) (0 CRITICAL, 0 HIGH, 1 MEDIUM); verdict=REVIEW_REQUIRED.

## Grounded Security Findings

### [MEDIUM] SOL-01 (SOL-PREC-01): Precision Loss in `previewReward`
- **Location:** `CortensorStakingVault_v2_fixed.sol:94` (`previewReward`)
- **Summary:** `previewReward` divides into `wholeUnits` before multiplying (line 95), truncating sub-unit balances to zero.
- **Exploit Scenario:** Stakers depositing `< 1e18` wei earn `0` rewards in `previewReward` due to floor division prior to multiplication.
- **Recommendation:** Multiply before dividing (`(stakedBalance[staker] * rewardRatePerSecond * elapsed) / 1e18`) in `previewReward`.
- **Invariant Property:** `invariant_nonzero_sub_unit_reward_previewReward: stake > 0 with elapsed > 0 and rate > 0 yields reward > 0 when numerator >= 1e18.`

## Proposed Foundry Invariants

- `invariant_nonzero_sub_unit_reward_previewReward: stake > 0 with elapsed > 0 and rate > 0 yields reward > 0 when numerator >= 1e18.`
