# Status

Version 0.1.0, OpenMinion `openminion==0.1.25`. State as of 2026-12-11. Every live claim below rests on a
signed bundle under `evidence/` that CI verifies against `keys/hallmarked.pub`.

## Works

- Model-free core: mechanical checks of a review against a git repo, signed hash-chained evidence
  bundle, offline `verify` that re-runs every check. Exercised end to end (README, "Walkthrough").
- Per-block probes against live providers: `evidence/probe-live` (Gemini free tier and OpenRouter
  `:free` models, 2026-12-09). Execution and tools worked on both providers; structured output, MCP and
  tasks worked with a recorded workaround.
- Generated notes: `docs/BUILDING_BLOCKS_TESTED.md` and `docs/WHAT_WE_LEARNED.md`, built only from
  verified bundles; every recommendation cites a table row.
- Offline test suite (`uv run pytest`), no network and no paid model calls.

## Implemented, not yet run live

- `review --pr`: multi-model review with two cross-provider judges and a second opinion.
- `triage --issue`, the three canaries (`worker`, `clean`, `judge`) and `report`.
- `post` (approval-gated, typed `yes`); tested only against a replaced GitHub call.

## Known issues

- The live probe ran on free tiers only: 12 of 24 results failed on provider quotas (OpenRouter
  `free-models-per-day`, Gemini HTTP 429), so memory, skills, delegation, permissions, sessions and
  diagnostics are not yet measured live.
- Two OpenRouter results do not name a rate limit (permissions, sessions); unconfirmed whether they are
  quota cut-offs or real behaviour.
- OpenMinion `output_type=list[...]` returns characters silently (openminion/openminion#1004).
- No Cortensor Portal run (no Portal key).

## Roadmap

1. Rerun the failed probe blocks on a paid tier (`probe --only delegation,diagnostics,memory,permissions,sessions,skills`).
2. Live `review --pr` on a public OpenMinion pull request, one `triage`, the three canaries, then `report`.
3. Fix PR for #1004 once the maintainers confirm it is in scope.
