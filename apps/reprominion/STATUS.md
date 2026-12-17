# Status — ReproMinion v0.1.0

**State:** working MVP, real-model demo verified on `openminion==0.1.27` (Python 3.14.9).

## Verified
- `openminion/openminion#1219` → **REPRODUCED** (`exit_code=1`), deterministic re-run identical
  (`demo/1219/verdict.json`, `demo/RUN_MANIFEST.json`). Real TokenRouter
  `deepseek/deepseek-v4.1-flash-1214-free` planner turn (~200 s) → 50-line failing repro.
- Approval gate both paths: deny → 0 tool calls; allow → dry-run comment draft only, never posted.
- `issue-reproduction` skill ingest admitted (`verified`); memory save/search verified.
- Test suite: **85 passed, 1 skipped** (real-model integration gated by `REPROMINION_REAL_MODEL=1`).
- Independent audit of 0.1.27: 5 defects found, 3 filed (#1242, #1243, #1244) with fix PRs
  (#1251, #1250, #1249).

## Known limitations
- A full one-shot `python -m reprominion demo` recording is not captured: free-tier model turns take
  minutes; `openminion doctor --check-turn` timed out at 80 s on the free TokenRouter model.
- `#1214` not yet run end-to-end (time).
- Sandbox is isolation-lite: per-issue venv + fresh workdir + scrubbed env + timeout; the static
  script guard is a review aid, not a security boundary.
- Sessions with multiple backing brain conversations: diagnostics inspect the latest (upstream #1242).
- Publishing a comment requires a GitHub token with issue write access and explicit approval.

## Roadmap
- Dockerised sandbox runner + parallel attempts, issue-range mode, comment posting with audit log,
  more providers/models, Prometheus-style run metrics, re-run when fix PRs land.
