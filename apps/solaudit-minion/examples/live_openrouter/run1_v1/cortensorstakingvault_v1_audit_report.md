# SolAuditMinion Pre-Triage Report — `CortensorStakingVault`

- **Risk Rating:** `BLOCK_DEPLOY`
- **Source File:** `CortensorStakingVault_v1.sol` (`98` lines, `sha256:7c1880e9a8932842`)
- **Solidity Pragma:** `^0.8.20`
- **Grounding Guard:** `PASS` (7 verified finding(s), 0 rejected)
- **Cross-Run Remediation Delta:** Initial baseline recorded (5 active rule(s): SOL-AC-01, SOL-PREC-01, SOL-REENT-01, SOL-RET-01, SOL-TXORIGIN-01).

## Executive Summary

Pre-triage of `CortensorStakingVault` identified 7 grounded finding(s) (2 CRITICAL, 1 HIGH, 4 MEDIUM); verdict=BLOCK_DEPLOY.

## Grounded Security Findings

### [MEDIUM] SOL-01 (SOL-RET-01): Unchecked Return in `stake`
- **Location:** `CortensorStakingVault_v1.sol:45` (`stake`)
- **Summary:** `stake` ignores the boolean return value of ERC-20 `transfer`/`transferFrom`.
- **Exploit Scenario:** Non-reverting ERC-20 tokens returning `false` silently fail inside `stake` while accounting state advances as if transfer succeeded.
- **Recommendation:** Check the boolean return value of ERC-20 `transfer`/`transferFrom` or use SafeERC20 in `stake`.
- **Invariant Property:** `invariant_checked_erc20_stake: false-returning ERC20 MUST revert `stake`.`

### [CRITICAL] SOL-02 (SOL-AC-01): Access Control in `setRewardRate`
- **Location:** `CortensorStakingVault_v1.sol:55` (`setRewardRate`)
- **Summary:** External/public privileged function `setRewardRate` lacks `onlyOwner` / role modifier or `msg.sender` authorization check.
- **Exploit Scenario:** Any unprivileged caller invokes `setRewardRate` directly, taking over admin parameters or draining protocol funds.
- **Recommendation:** Add `onlyOwner` (or role-based access control) to `setRewardRate` and validate non-zero recipients.
- **Invariant Property:** `invariant_only_owner_mutates_setRewardRate: non-owner call to `setRewardRate` MUST revert.`

### [CRITICAL] SOL-03 (SOL-AC-01): Access Control in `emergencyDrain`
- **Location:** `CortensorStakingVault_v1.sol:59` (`emergencyDrain`)
- **Summary:** External/public privileged function `emergencyDrain` lacks `onlyOwner` / role modifier or `msg.sender` authorization check.
- **Exploit Scenario:** Any unprivileged caller invokes `emergencyDrain` directly, taking over admin parameters or draining protocol funds.
- **Recommendation:** Add `onlyOwner` (or role-based access control) to `emergencyDrain` and validate non-zero recipients.
- **Invariant Property:** `invariant_only_owner_mutates_emergencyDrain: non-owner call to `emergencyDrain` MUST revert.`

### [HIGH] SOL-04 (SOL-REENT-01): Reentrancy in `withdrawCollateral`
- **Location:** `CortensorStakingVault_v1.sol:68` (`withdrawCollateral`)
- **Summary:** `withdrawCollateral` performs an external `.call` before mutating state variable `ethCollateral` (line 70) without a `nonReentrant` guard.
- **Exploit Scenario:** A malicious receiver contract re-enters `withdrawCollateral` inside `receive()` before `ethCollateral[msg.sender]` is decremented, draining all ETH collateral.
- **Recommendation:** Apply Checks-Effects-Interactions (decrement state before `.call`) and add `nonReentrant` to `withdrawCollateral`.
- **Invariant Property:** `invariant_collateral_solvency_withdrawCollateral: vault ETH balance >= sum(ethCollateral) across reentrant calls.`

### [MEDIUM] SOL-05 (SOL-TXORIGIN-01): Authorization in `claimRewards`
- **Location:** `CortensorStakingVault_v1.sol:75` (`claimRewards`)
- **Summary:** `claimRewards` checks `tx.origin`, which breaks smart-contract wallets and is vulnerable to phishing/relay spoofing.
- **Exploit Scenario:** Smart-contract wallets (Safe/AA) are permanently blocked from `claimRewards`, and phishing contracts can relay calls via victim EOA.
- **Recommendation:** Remove `tx.origin` checks in `claimRewards` and authorize solely via `msg.sender`.
- **Invariant Property:** `invariant_contract_wallet_can_claimRewards: smart-contract staker can invoke `claimRewards`.`

### [MEDIUM] SOL-06 (SOL-RET-01): Unchecked Return in `claimRewards`
- **Location:** `CortensorStakingVault_v1.sol:79` (`claimRewards`)
- **Summary:** `claimRewards` ignores the boolean return value of ERC-20 `transfer`/`transferFrom`.
- **Exploit Scenario:** Non-reverting ERC-20 tokens returning `false` silently fail inside `claimRewards` while accounting state advances as if transfer succeeded.
- **Recommendation:** Check the boolean return value of ERC-20 `transfer`/`transferFrom` or use SafeERC20 in `claimRewards`.
- **Invariant Property:** `invariant_checked_erc20_claimRewards: false-returning ERC20 MUST revert `claimRewards`.`

### [MEDIUM] SOL-07 (SOL-PREC-01): Precision Loss in `previewReward`
- **Location:** `CortensorStakingVault_v1.sol:86` (`previewReward`)
- **Summary:** `previewReward` divides into `wholeUnits` before multiplying (line 87), truncating sub-unit balances to zero.
- **Exploit Scenario:** Stakers depositing `< 1e18` wei earn `0` rewards in `previewReward` due to floor division prior to multiplication.
- **Recommendation:** Multiply before dividing (`(stakedBalance[staker] * rewardRatePerSecond * elapsed) / 1e18`) in `previewReward`.
- **Invariant Property:** `invariant_nonzero_sub_unit_reward_previewReward: stake > 0 with elapsed > 0 and rate > 0 yields reward > 0 when numerator >= 1e18.`

## Proposed Foundry Invariants

- `invariant_checked_erc20_stake: false-returning ERC20 MUST revert `stake`.`
- `invariant_only_owner_mutates_setRewardRate: non-owner call to `setRewardRate` MUST revert.`
- `invariant_only_owner_mutates_emergencyDrain: non-owner call to `emergencyDrain` MUST revert.`
- `invariant_collateral_solvency_withdrawCollateral: vault ETH balance >= sum(ethCollateral) across reentrant calls.`
- `invariant_contract_wallet_can_claimRewards: smart-contract staker can invoke `claimRewards`.`
- `invariant_checked_erc20_claimRewards: false-returning ERC20 MUST revert `claimRewards`.`
- `invariant_nonzero_sub_unit_reward_previewReward: stake > 0 with elapsed > 0 and rate > 0 yields reward > 0 when numerator >= 1e18.`
