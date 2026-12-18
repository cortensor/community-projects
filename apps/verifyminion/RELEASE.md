# Release History — VerifyMinion (`cortensor-verifiable-router`)

## v0.1.0 (2026-12-18)
- Initial Cortensor Hackathon #5 release built on `openminion==0.1.27`.
- Added multi-miner PoI/PoUW semantic quorum router, Jensen-Shannon epistemic divergence scorer, and domain-separated SHA-256 Merkle commitments.
- Added deterministic Python AST (`ast.parse`) & JSON schema tool-call validator.
- Added approval-gated `x402` Proof-of-Inference receipt emitter and offline/edge cryptographic replay verifier.
- Deployed live 3-LLM Cloudflare Workers AI workbench & Cortensor-compatible router gateway (`cortensor-verifiable-router.hoaicoder0503.workers.dev`).
- Shipped 14 automated `pytest` tests and reproducible `openminion==0.1.27` `CortensorProvider` SDK audit (`OpenMinion/openminion#1283`).
