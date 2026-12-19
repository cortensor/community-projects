# Cortensor Hackathon #5 — Submission: Garapan Watch

- **Builder:** gmXBT (solo), registered on DoraHacks (hackathon 2418)
- **Project:** Garapan Watch — read-only monitoring agent for daily testnet
  operations, built with the OpenMinion 0.1 Python SDK (0.1.26)
- **Repo:** (this repository)
- **Demo video:** `demo/garapan-watch-demo.mp4` (88.6s, real run output)
- **Working example:** `python -m garapan_watch.cli --sample --no-model --approve`
  (deterministic) and `--sample --approve` with any configured OpenMinion
  provider (real model-backed run; sample output in `docs/sample-brief.md`)
- **SDK workflow:** `Agent` + run-scoped `@tool(min_scope="READ_ONLY")`
  functions + `forced_tools` + explicit `session_id` + `ProviderError` /
  `TurnTimeoutError` handling — see README "OpenMinion SDK workflow used"
- **Building Blocks Tested / What We Learned:** [FEEDBACK.md](FEEDBACK.md)
  — 8 rough edges with reproduction context, incl. freshness-guardrail
  refusal on dated tool data (F4) and provider error bodies being dropped
  (F3)
- **Safety:** read-only, no keys/seeds, no signing/spending/mainnet, human
  approval gate before any posting (posting is a stub)
- AI-assisted development was used, as allowed; author can explain/demo.
