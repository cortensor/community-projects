# Release Notes - Cortensor Starter

## v0.1.0 - 2026-12-17

The Cortensor Hackathon #5 submission, built Dec 14 to 17 and pinned to `openminion==0.1.26`
(also checked on 0.1.27 on Dec 17: tests and the offline first run pass).

- `starter init`: project-local OpenMinion config built with `openminion config init`, four
  agents (`offline`, `local`, `portal`, `router`), in-process runtime, no daemon. The default
  agent is always one that can start. The local model runs as a `<model>-ctx8k` variant (same
  weights, no download) unless you pass `--keep-window`.
- `starter doctor`: 12 first-run checks, each with a fix and an upstream issue link where one
  exists: Python, the OpenMinion version, the project config and a stray daemon (#603), proxy
  settings (#834), Ollama, the local model and its context window (#725), Portal's live
  completion rate (#888), the Portal key and the models it can use, the router profile
  (#1133), and the GitHub search quota.
- `starter explain`: a known-issue agent over OpenMinion's public tracker. The search runs in
  code first (live GitHub search, a bundled snapshot of 381 issues as fallback); a check turn
  reads the best match as short fields and answers in six labeled lines. The code checks the
  issue numbers, the quoted evidence, and whether the issue reports the suggested workaround
  or next step failing; if it does, the CLI quotes the issue's failing row and its working row.
  An answer in prose gets one follow-up turn with its own instructions. When nothing is
  confirmed, a draft turn in the same session writes a bug report only after you approve.
  `--model` runs another model on the same route (`--profile portal --model gemma4`). When
  OpenMinion stops a turn, explain prints the cause from OpenMinion's own session store, for
  example Portal's 502 to the closure judge.
- `starter receipts`: one JSON line per agent turn with route, model, model calls by purpose,
  tokens, time, run and request ids, approvals, match and errors.
- `starter trial`: one keyless request to the public Cortensor router trial route.
- Ten repro scripts (`make repros` runs the nine offline ones, `make repro-portal` the Portal
  one) and issue drafts and comments for OpenMinion and Cortensor in `upstream/FINDINGS.md`.
- 85 offline tests, a live test for the local profile (`make live`), and GitHub Actions CI on
  Python 3.11 and 3.12.
