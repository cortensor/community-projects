# docstruth

An OpenMinion agent that checks OpenMinion's docs against the installed release. Cortensor Hackathon #5 entry; the source of truth is https://github.com/edycutjong/docstruth (this folder links it and carries the required notes).

## What it is
docstruth is an OpenMinion agent that reads OpenMinion's own docs and gives every sentence proposed as a claim (by the agent, or from a claims file) one of four verdicts: VALID, INVALID, NOT_RUN or UNCHECKABLE; a sentence nobody proposes gets none. The agent proposes which sentences are claims. Deterministic checkers run the real CLI in a throwaway sandbox of the pinned release (`openminion==0.1.24`) and decide the verdict; a mismatch is re-observed in a second fresh home root before it can be INVALID. A model never sets one.

## Links
- Source repo and README: https://github.com/edycutjong/docstruth (public)
- Live site: https://docstruth.edycu.dev (pitch deck: https://docstruth.edycu.dev/pitch/)
- For judges, every number checked from a fresh clone: https://docstruth.edycu.dev/judge/
- Generated report: https://docstruth.edycu.dev/report/
- Release (latest; v0.1.2 on 2026-11-28): https://github.com/edycutjong/docstruth/releases/latest
- Demo video (1-5 min): https://youtu.be/3I723yUCOQQ
- Building Blocks Tested: https://github.com/edycutjong/docstruth/blob/main/BUILDING_BLOCKS_TESTED.md
- What We Learned: https://github.com/edycutjong/docstruth/blob/main/WHAT_WE_LEARNED.md
- Upstream reports: https://github.com/openminion/openminion/issues/1103 (ours); `sessctl` = https://github.com/openminion/openminion/issues/966 (another contributor's, found independently)
- Fix PR: https://github.com/openminion/openminion/pull/1115 (ours, for #1103; open; reviewed 2026-12-12 by an OpenMinion org member, who confirmed the failure is real and requested a narrower fix scope; revised the same day to that scope; #1103 is labeled bug and status:contributor-in-progress)

## Run it (no key, no model)
```
git clone https://github.com/edycutjong/docstruth && cd docstruth
./reproduce.sh --replay
```
Needs `uv` and `git`. With `OPENROUTER_API_KEY` set, `./reproduce.sh` first runs the agent live on two doc sections. Expected output: `DEMO.md`. Cold run from a fresh public clone on 2026-11-28 (empty uv and docstruth caches, no model keys): exit 0, 255 s wall clock (clone 1 s, `./reproduce.sh --replay` 254 s); full output in `evidence/cold-run-2026-11-28.txt`.

## OpenMinion SDK workflow
`Agent(output_type=ClaimList)` proposes claims, one turn per heading section (the default path, used in the live runs). A reply that fails validation raises `AgentOutputValidationError`; docstruth salvages its `raw_text` row by row, then sends one re-prompt that quotes the error's `validation_error` (in the 2026-11-28 runs that turn returned every `ClaimList`). An optional fan-out path (run on echo only; experiment, not the live path) uses `subagent(...)` per doc page with `timeout_seconds` and read-only `@tool`s; `forced_tools` is set as an attribute on the child Agent because `subagent()` has no such parameter, and its enforcement was not measured; the section text is inlined in the message. An experiment variant (one subagent per section) counted 0 of 4 sections; the per-page path ran on echo only. `ProviderError`, `AgentOutputValidationError` and `TurnTimeoutError` are each raised and handled. Every call is listed with its result in `evidence/sdk-calls.md`.

## Results (openminion 0.1.24, measured 2026-11-27 and 2026-11-28)
- 69 labelled claims replayed through the guard and checkers: 16 VALID, 1 INVALID, 45 refused for cause (`no_checker`), 5 not claims, 2 guard-rejected.
- The one INVALID: `sessctl --help` exits 1 (`ModuleNotFoundError: web3`) on a base install, while `docs/runtime-surfaces.md` lists it as a companion CLI. Re-checked twice. It was found by an AI-assisted labelling audit and replayed through the checkers, not discovered by the live agent.
- Planted-error control: 3 planted value errors flagged INVALID, 0 false INVALID on 3 controls.
- Live model run on one free-tier model (`particle-ai/particle-1:free`): 1 of 2 sections read, 5 model-proposed claims, 4 VALID, 0 INVALID. After the re-prompt began quoting the SDK's validation errors (2026-11-28), three more runs of the same two sections recovered every first-reply validation failure (6 of 6 sections returned a `ClaimList`; 4 VALID per run, 0 INVALID; section 2's claims were all refused by the guard). On the section the census flagged (the companion-CLI list with `sessctl`) the model proposed no claim in 3 of 3 runs (`evidence/live-2026-11-28/`). On the three-doc live run, 3 of 24 sections were read. Free-tier models were the weak half; we report that rather than hide it.
- 130 tests (`uv run pytest -q`). GitHub Actions runs `ruff`, the tests, `./reproduce.sh --replay`, gitleaks and pip-audit on every push; the latest runs on main pass (ci, reproduce, security, codeql, site), and the badges in the README show it. The first runs on 2026-11-28 failed with 0 steps (account billing); every run since has executed.

## Bonus
Status 2026-12-12: The `sessctl` crash docstruth flagged on 2026-11-27 was reported upstream by another contributor as https://github.com/openminion/openminion/issues/966 (2026-12-03; their fix PR #970 is open), so we did not file a duplicate; it still fails on 0.1.26 (evidence/upstream-repro-0.1.26.txt). `agent list` / `agent inspect` exit 1 on a fresh config (`no such table: daemon_registry`, 0.1.24 and 0.1.26): filed as https://github.com/openminion/openminion/issues/1103, with the root cause (the `agent` operator opens AgentRegistryStore without running the storage migrations) and a fix PR, https://github.com/openminion/openminion/pull/1115 (open against dev; reviewed 2026-12-12 by an OpenMinion org member, who confirmed the failure is real and requested a narrower fix scope; revised the same day to that scope; #1103 is labeled bug and status:contributor-in-progress). Pinned to openminion 0.1.24; 0.1.25 (2026-12-03) and 0.1.26 (2026-12-10) shipped since. A recheck of the saved baseline on 0.1.26 changed 0 of 95 verdicts and `sessctl --help` still exits 1 (evidence/recheck-0.1.26.txt).

## Not built
`doctor_field`, `importable`, `snippet_runs`, `graph status`, `agent inspect`, the doc-patch generator. Cortensor Portal was not tested (no access). Gemma 4 (`google/gemma-4-31b-it:free` on OpenRouter) was tried once and returned 429 on 20 of 20 requests, so no output was obtained.
