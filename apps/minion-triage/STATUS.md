# Project Status – Triage Minion

**Maintainer:** @RoQuKftas
**Current Version:** v0.1.0 (2026-12-06)
**Status:** Active (Cortensor Hackathon #5 submission)

## Current State

- One repeatable workflow on the OpenMinion 0.1 Python SDK: fetch the newest
  untriaged issues of a repository, classify each one (kind, area, severity,
  missing reproduction, suggested labels, next action), write a Markdown + JSON
  brief, and record what was triaged in `state/seen.json` so the next run is
  incremental.
- Two modes: `--mode tools` (model calls `fetch_new_issues` and an
  approval-gated `propose_label_change`) and `--mode inline` (3–4 provider calls
  per run, so it also fits a rate-limited gateway).
- Real model-backed run recorded: `gpt-oss-20b` on a key-less OpenAI-compatible
  gateway, `openminion==0.1.25`, 2026-12-06 22:13–22:16 KST, four live issues of
  `openminion/openminion` (#1012, #1011, #1010, #1009) →
  `reports/triage-2026-12-06-2213.md`. No Cortensor Portal access yet.
- 9 offline tests (`pytest -q`, ~1 s, no network, no model), plus a scripted
  OpenAI-compatible model that exercises a whole turn and records every request.
- Demo video: 1:48, 1280×720 — `https://github.com/RoQuKftas/minion-triage/raw/main/video/minion-triage-demo.mp4`
- Findings: 10 building-block observations with repro commands and logs
  (`BUILDING_BLOCKS_TESTED.md`), ranked as product feedback in
  `WHAT_WE_LEARNED.md`.

## Next Steps

- Re-run once Cortensor Portal access is granted (`cortensor-portal` preset) and
  record a second demo with a metered key, which also makes the tool-using mode
  affordable.
- Run `followup` in the same session with a provider that allows several turns
  per minute; the session-recall probe (F-10) is the one gap left unproven.
- Add a `--dry-run` report diff so a maintainer can see what changed between two
  triage runs.

## Known Issues

- The default tool catalog is 106 tools / 47.2 KB of schema when `tools=` is
  omitted (upstream F-02); this project always passes its own tool list.
- A tool-using turn costs 8 provider calls upstream (F-01); the `inline` mode
  exists so the workflow still completes on free endpoints.
- On the key-less demo gateway only one reply per 45 s is allowed, so
  `scripts/run_live.py` paces requests through a local proxy.
- `sessctl` (upstream) requires the optional `blockchain` extra; the ledger here
  is a JSON file rather than the session CLI, so the project does not depend on it.
