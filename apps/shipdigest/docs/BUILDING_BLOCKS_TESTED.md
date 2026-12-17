# Building Blocks Tested — ShipDigest

Project: release-digest agent on OpenMinion 0.1.24 (PyPI), Python 3.12.
Diary written as the work happened (2026-12-04); entries are dated and
factual. Full diary also lives in the source repo
(https://github.com/mbahmusang/shipdigest, `FINDINGS.md`).

## Building blocks exercised

- PyPI install of `openminion==0.1.24` into a clean venv: clean, imports fine.
- CLI surface: `setup`, `config init`, `doctor`, `scaffold`.
- Python SDK: `openminion.api.Agent` (`run`, typed `AgentRunResult`).
- Provider system: `echo` preset via `config init`; `ollama` and
  `openai` presets via `setup` (both hit Finding 7 below).
- Runtime internals visible in result metadata: sessions, memory
  capture, telemetry, tool registry bootstrap
  (File/Code/Exec/Browser/Search tools).

## Findings

1. **Inconsistent provider surfaces (setup vs config init).**
   `openminion setup --provider echo --no-chat` fails with
   "Unsupported provider preset 'echo'" and lists 20 presets without
   echo, while `openminion config init --provider echo` succeeds and
   writes a working config. A new builder following the setup path
   concludes echo does not exist. Expected: both surfaces accept the
   same preset list.
2. **A single trivial turn spends 4 internal LLM calls before/around
   the agent's own work.** With the echo provider,
   `Agent.run("Digest this changelog: ...")` reported
   `llm_call_counts_by_purpose` = entry 1, freshness_classify 2,
   reflect 1, act/decide 0. Nothing in the run output explains that
   classification/reflection calls happen per turn. On a metered
   provider this is real cost a builder cannot predict from the docs.
3. **Token usage is silently unmetered under echo.** All usage fields
   reported 0 with coverage marked "missing" for every event class,
   yet `telemetry_recorded: true`.
4. **`AgentRunResult` repr floods logs.** Printing the result object
   dumps the full raw metadata (tens of KB). `result.text` is the
   usable field; the docs/examples path we found does not warn about
   this.
5. **What worked well:** `Agent()` with no explicit config path picked
   up the project-local `.openminion/agents.json` automatically, the
   run completed in 814 ms with a persisted session and memory
   capture, and the metadata is genuinely rich once you know where to
   look (run_id, thread decisions, memory envelope status).
6. **The official submission path was a dead end in the docs** (as of
   2026-12-04, re-checked 2026-12-17): the Hackathon #5 docs still say
   the dedicated submission repository URL "will be added before
   kickoff", and neither GitHub org (cortensor, openminion) has such a
   repo. This PR follows the de facto participant pattern of adding
   `apps/<name>/` to cortensor/community-projects.
7. **HEADLINE BUG — every real model provider fails before the first
   HTTP request** with
   `ProviderError: InvalidURL: Invalid port: ':1]'` (Ollama and OpenAI
   alike; echo works). Standalone repro with ruled-out causes:
   `REPRO-invalid-url.md`.
8. **Follow-up experiment on Finding 7 (negative result):** rewriting
   the provider base_url three ways (`http://127.0.0.1:11434`,
   `http://localhost:11434`, `http://[::1]:11434`) leaves the error
   byte-identical — the mangled URL is not the configured provider
   base_url.
9. **Version scope widened:** upgrading to `openminion==0.1.25`
   reproduces the identical failure. The bug is live in the current
   release, not a stale-version artifact.
