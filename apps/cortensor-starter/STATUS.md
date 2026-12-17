# Project Status - Cortensor Starter

**Maintainer:** @Sanchay117
**Current Version:** v0.1.0
**Status:** Active

## ✅ Current State
- `starter init` writes a project-local, in-process OpenMinion 0.1.26 config with four profiles: `offline`, `local` (Ollama), `portal` (Cortensor Portal) and `router` (your Cortensor router). The local model runs as an 8,192-token-window variant, because OpenMinion leaves Ollama on its 4,096-token default.
- `starter doctor` runs 12 first-run checks, each with a fix and, where one exists, the upstream issue.
- `starter explain` is the example agent: tracker search in code, a check turn that reads the best match, evidence checks in code (issue numbers, a quoted phrase of the error, a workaround the issue shows failing), and an approval-gated draft turn when nothing is confirmed. Run end to end on local `llama3.1:8b` through Ollama on a known and an unfiled error.
- `starter receipts` keeps one receipt per agent turn: model calls by purpose, tokens, time, run and request ids, approvals.
- `starter trial` sends one keyless request to the public router's trial route.
- 85 offline tests (no model, no network), a live test for the local profile, and CI on Python 3.11 and 3.12.
- The run shown in the video, kept as evidence: transcript, receipt and model calls in `runs/2026-12-16-take3/`; every measurement in `BUILD_LOG.md`.
- Ten repro scripts (`make repros` runs the nine offline ones; `make repro-portal` needs a key) and eleven upstream findings: five new (four for openminion/openminion, one for both Cortensor and OpenMinion), six adding evidence to known issues (`upstream/FINDINGS.md`).

## 🔧 Next Steps
- Run the example agent on Gemma 4 through Ollama, and finish one Portal run on `gemma4` once Portal's router stops timing out; add both to `BUILDING_BLOCKS_TESTED.md`.
- Follow the five issues filed on Dec 17 (openminion #1253 to #1257) to a fix. Findings 3 and 4 are small enough for a fix PR once the maintainer confirms the scope.
- Re-test on each new OpenMinion release (`make test`, then `make live`) and move the pin. Checked 0.1.27 on Dec 17: the offline tests and first run pass and the nine offline repros still reproduce; the pin stays on 0.1.26, the version every live run used.
- A second example workflow that uses the same profiles, doctor and receipts.

## 🐞 Known Issues
- Small local models sometimes answer without reading an issue. The starter retries once in a fresh session and flags any answer that is still a guess.
- llama3.1:8b often suggests `--reset-session` for #603, the flag #603's own results table shows failing (rc=1). The starter checks the workaround and the next step against the issue's text and prints the issue's statement and the command it shows working; it does not rewrite the agent's answer.
- The `portal` profile ran live on Dec 15 2026 with a free key, but no run has finished yet: on `oss-20b` Portal answers OpenMinion's closure judge with HTTP 502 (finding 11), and on `gemma4` (`--model gemma4`) the judge passes but Portal's router timed out at 437 s in both runs. The `router` profile has not run: the public router's trial request timed out (504 after 301 s on Dec 14) and we run no node.
- One `starter explain` makes 7 to 15 model calls on OpenMinion 0.1.26 (a check turn, plus a retry or a draft turn when needed), so an answer takes 1 to 3 minutes on a laptop model.
- Drafts written by an 8B local model are thin (one said "Steps to reproduce: N/A"). The versions, platform and the error as pasted are added by code, and you review every draft before filing it.
