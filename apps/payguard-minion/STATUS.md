# Status

- Project: payguard-minion
- Category: apps
- Owner: @affiliatedirga-tcs
- Status: active
- Version: v0.1.0
- Last updated: 2026-12-16

## Summary

PayGuard Minion is an OpenMinion agent that pays on Stellar testnet inside hard policy guardrails: destination allowlist, per-payment and daily limits, human approval for the write tool, and an append-only audit log. The model proposes; deterministic code disposes.

## Current

- OpenMinion 0.1 SDK (openminion==0.1.25) with a real model-backed run.
- Guarded payments, remittance quote, path payment execution, USDC trustline setup, invoice verification, and a web dashboard.
- Proof on Stellar testnet: 1 XLM allowlisted payment (ledger 6224291); 50 XLM blocked; non-allowlist blocked; path payment 0.1 USDC for 0.0420992 XLM.
- Source: https://github.com/affiliatedirga-tcs/payguard-minion
- BUIDL: https://dorahacks.io/build/54315
- Demo: docs/demo/payguard-demo-animated.mp4

## Known limitations

- Testnet only; not for mainnet funds.
- Policy limits and allowlist are configured locally by the operator.

## Roadmap

- Harden policy configuration and dashboard UX based on reviewer feedback.
