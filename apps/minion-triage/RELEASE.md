# Release Notes – Triage Minion

## v0.1.0 – 2026-12-06 (Cortensor Hackathon #5 submission)

- First release: `minion-triage triage|followup` on `openminion==0.1.25`,
  `--mode tools` and `--mode inline`, `--replay` for a model-free render.
- SDK surfaces used: `Agent` context manager, `run()`, `output_type` typed
  output, `@tool(min_scope=…, idempotent=…)`, `approval_callback`, session id
  reuse across processes, provider-neutral config (20 presets plus a custom
  OpenAI-compatible base URL).
- Real model-backed run recorded on 2026-12-06 22:13 KST against
  `openminion/openminion` issues #1012, #1011, #1010, #1009; report, JSON copy,
  ledger and the three gateway requests are included under `reports/`, `state/`
  and `runs/`.
- 9 offline tests, a scripted OpenAI-compatible model for whole-turn inspection,
  and a recorded report fixture for CI (`--replay`).
- 10 building-block findings published with reproduction commands and log paths
  (`BUILDING_BLOCKS_TESTED.md`, `WHAT_WE_LEARNED.md`).
- Demo video rendered from the recorded run (1:48, 1280×720).
- Note for reviewers: the same build found that two of its own draft bug reports
  were already open upstream (#717 on retries, #720 on the closure judge) and that
  the `sessctl`/`web3` crash is #966 with fix PR #970 — kept out of the tracker
  rather than filed as duplicates.
