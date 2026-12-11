# What We Learned

Feedback from building docstruth on OpenMinion `0.1.24`, in priority order. Each item names its evidence in `findings/building-blocks.jsonl`; items already on OpenMinion's tracker (searched 2026-11-27) say so and are not claimed as new.

## What we learned about the idea

1. **Deterministic checking is the reliable half; free-model extraction is the weak half.** On frozen labels (53 claims at v0.1.21, 3 INVALID), free-tier extractor runs found 0 INVALID that survived re-check, and the controlled experiment yielded a gold-matched claim in 1 of 4 sections. Two of those 3 INVALID labels (`g36`, `g37`) are wording errors no implemented checker decides, so the 69-claim replay refuses them as `no_checker`; the third (`g44`, `sessctl`) is the one the checkers reproduce. The 69 claims are the 53 relocated to v0.1.24 plus 26 labelled in the changed lines, minus 10 left out of the claims file with a note naming the kind of checker each would need (a path, a file mode, a setup run; `evidence/gold/claims-file-v0.1.24.not-converted.json`); of the 69 kept, 45 state behaviour no implemented checker observes and are refused as `no_checker`. The checkers, run on labelled claims, are exact and repeatable (replay: 69 claims; re-check of the packaged 95-verdict baseline: 0 verdict changes). We report the 1 INVALID as a labelled-claim finding, not a model discovery.
2. **Refusing is a feature.** 45 of 69 claims were refused for cause (`no_checker`) rather than guessed, and a planted-error control flagged 3 of 3 planted errors with 0 false INVALID.

## Actionable feedback for OpenMinion

1. **`sessctl` does not start on a base install** (bb-01, medium, draft not filed). `modules/session/cli.py:32` imports the blockchain package at module level; the docs list it as a companion CLI. Lazy-import it, or mark it in `runtime-surfaces.md` as needing an extra.
2. **A tool that needs confirmation should fail with a typed error in headless runs** (bb-11, medium). A bare `@tool` is `WRITE_SAFE`; in a subagent with no interactive channel the turn ends as `AgentOutputValidationError` with `raw_text` "Policy confirmation required". A `PolicyConfirmationRequired` error, or a warning when attaching such a tool to a non-interactive agent, would surface it at once. Related open issues: #464, #745, #883.
3. **The `openminion: ` persona prefix and typed output** (bb-02, bb-12). 11 of 15 reached sections ended in an unsalvaged `AgentOutputValidationError`, all starting with that prefix: 8 were markdown prose, 1 an SDK task-conditions rejection, 2 fenced JSON the prefix may have blocked. The prefix (open #567) explains at most those 2. A salvage that scans `raw_text` for a fenced JSON list recovered one case that the experiment harness's own salvage missed. In the later extractor runs every failed section (6 failure rows) was one misnamed key: the model wrote `claim`, `text` or `statement` for `quote`, although our instructions name that key and show an example. `output_type` is validated only after the reply and no schema is sent with the request (bb-13; known as #853): send the schema, or give one repair turn with `validation_error`. Done client-side, that repair turn recovered every first-reply failure in three later runs of the two canonical sections (6 of 6, `evidence/live-2026-11-28/`).
4. **`agent list` exits 1 on a fresh config** (bb-10, low, draft not filed): `no such table: daemon_registry`.
5. **429 handling** (bb-05, low): 12 requests within 7-9 s before `RATE_LIMITED`. Honour `Retry-After` and back off. Known upstream (#717, #759).
6. **`subagent()` has no `forced_tools` parameter** (bb-04): `forced_tools` only reaches the payload when set as an attribute, and there is no way to see whether it was enforced.
7. **Docs gaps worth one line each**: `Agent(model=...)` raises `ConfigError` on echo (bb-08); `config export` is YAML-only while `config show` is JSON.

## What we would do next

Run the extractor on a model with a real quota (the free tiers allowed 20 requests per day on Gemini), widen from three docs only after precision is measured, and build the `graph status` and `agent inspect` checkers that were cut. The historical corpus (value changes mined from the docs' git history) was not run.
