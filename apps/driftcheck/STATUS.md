# Status

- Version: v0.1.0 (2026-11-11), standalone repository: https://github.com/chaboss-work/driftcheck
- State: working. Full run on the published OpenMinion docs (99 pages, 1,776 claims) against
  `openminion==0.1.20` with a local qwen2.5 7B model through Ollama; 27 tests pass without a model.
- Results: 11 static mismatches, 3 confirmed drift, 7 false positives filtered by the agent,
  agreement with a manual check on 10 of 10 decided findings (`reports/site/report.md`).
- Known issues: `forced_tools` is not enforced on Ollama, so runs are bounded by a per-finding tool budget;
  `output_type` on a 7B model is replaced by `submit_facts` / `submit_issue` tools (see BUILDING_BLOCKS.md).
- Upstream: issues openminion/openminion#724, #725, #726, #727 and a reproduction on #720.
  Fix PR for #725 (send `num_ctx` to Ollama): https://github.com/openminion/openminion/pull/737
- Not tested: Cortensor Portal and Gemma4 (no access in the build environment).
- Roadmap: run in CI on each docs release, compare two package versions, Portal provider once access opens.
