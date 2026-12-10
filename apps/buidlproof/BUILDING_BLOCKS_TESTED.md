# Building Blocks Tested — BuidlProof on OpenMinion 0.1.22

What we tested, what worked, what differed, and what we learned. Everything
below was verified against the installed `openminion==0.1.22` wheel and the
official docs at openminion.com/docs during the build (28 Nov 2026). Where a
block could not be exercised end to end without a paid provider key, we say
so instead of implying it was run.

## 1. Agent facade and decorated tools — WORKED

- `from openminion import Agent, tool` with
  `@tool(min_scope="READ_ONLY", idempotent=True)` behaves exactly as the
  Python SDK Quickstart shows. All six BuidlProof checkers are exposed this
  way in `buidlproof/tools.py` (five category checkers plus the claim
  extractor).
- Verified live with the credential-free echo provider: an `Agent` run with
  a decorated tool and `forced_tools` completed with `run_state=completed`,
  and a second turn in the same `session_id` continued the session. Our
  `buidlproof sdk-check` command reproduces this in an isolated config.
- Honest limit: echo proves wiring (config, session, run lifecycle). It does
  not call a model, so it does not prove model-selected tool use.

## 2. Typed output (Pydantic) — WORKED, with a design note

- `output_type=` and `AgentOutputValidationError.raw_text` exist as
  documented. Our `ProofReport` is a Pydantic model, but it is produced by
  the deterministic engine, not by the model: an auditor's verdicts must be
  reproducible, so the LLM layer explains tool results instead of inventing
  the report. The typed model still does its job — the renderer only reads
  validated objects, and invalid snapshots fail loudly on load.

## 3. Subagents and handoffs — RUN LIVE PER CATEGORY (29 Nov 2026)

- Real signatures, introspected from the wheel:
  `subagent(parent, *, instructions, model, tools, output_type, name,
  timeout_seconds, deadline_iso, memory, memory_posture, memory_grant_id)`
  and `Handoff(target, name=None, description=None)`, passed via
  `handoffs=[...]` on `Agent`.
- BuidlProof builds one bounded subagent per claim category from the
  orchestrator, plus standalone category agents exposed as handoffs
  (`buidlproof/agent.py`).
- Live run (28 Nov 2026, OpenRouter free tier, model
  `nvidia/nemotron-3-ultra-550b-a55b:free`): the orchestrator built its
  category subagents and called `extract_readme_claims` through the real
  tool loop, returning the correct grouped counts for BriefMinion
  (5 link, 3 setup, 2 tests). The tool loop itself works live. A
  single-turn full audit then stopped on the free tier's decision token
  budget, and the account-wide free-models-per-day quota ran out
  (50 requests/day without credits). Practical consequence: on the free
  tier, audit per category in separate turns (exactly what the subagents
  are for) and keep each turn small. The deterministic runner remains the
  source of truth and produces the identical Proof Report with no model
  at all.
- Live per-category run (29 Nov 2026, same model and tier, fresh clone of
  BriefMinion at `/tmp/briefminion-live`, target commit `a60aa83`): one
  small turn per category, each child calling only its own check tool and
  reporting the tool verdict verbatim.
  - Tests (2 claims): 2 PASS, live. Both "37 tests" claims returned the
    tool verdict "Found 37 test cases in 5 files" (test_agent.py: 8,
    test_mock_e2e.py: 2, test_models.py: 4).
  - Setup (3 claims): 3 PASS, live. All three setup steps returned their
    tool verdicts verbatim (`python3 -m venv .venv`, `pip install -r
    requirements.txt` found at requirements.txt, `pip install -e .`).
  - Links (5 claims): NOT verified through the LLM loop. In both link
    turns (3 + 2 claims) the model refused to call the check tool and
    answered with a grounding refusal instead ("couldn't provide a
    grounded current general answer ... Missing exact-date evidence").
    A rephrased tool-first retry then hit OpenRouter's
    free-models-per-day quota, which the day's turns had exhausted; no
    paid credits were added. The deterministic engine checked the same
    5 links in the same session: all 5 PASS (HTTP 200, including the
    YouTube link, no 429, no retry needed), so the deterministic report
    still stands at 10/10 PASS.
  - Orchestrator probe the same morning: `extract_readme_claims`
    through the real tool loop returned the correct grouped counts again
    (5 link, 3 setup, 2 tests).
- Links retry (30 Nov 2026, same model and tier, one URL per turn, same
  directive prompt, one retry per URL; raw results in
  `examples/live-audit-links-2026-11-30.json`, with the 29 Nov per-category
  runs in `examples/live-audit-2026-11-29.json` and the first links retry
  in `examples/live-audit-links-retry-2026-11-29.json`):
  - 3 of 5 links verified live through the LLM tool loop, all PASS
    (HTTP 200): the YouTube demo link, `dorahacks.io/build/51475`, and
    `dorahacks.io/hackathon/2418/detail`. Two of those verdicts arrived
    wrapped in an `{"outputs": {"data": ...}}` envelope, so a naive
    substring check for `"status"` misses them — the raw text must be
    inspected, not just pattern-matched.
  - The BriefMinion repo link was NOT verified live: the model refused
    to call the tool in both attempts with the same grounding refusal as
    29 Nov ("Missing exact-date evidence for an exact-date freshness
    answer"). The refusal is model behaviour, not a dead link: the
    deterministic checker re-ran the same URL the same morning and got
    HTTP 200 (PASS).
  - The OpenMinion repo link was NOT verified live: both attempts hit
    OpenRouter's `free-models-per-day` quota, exhausted after the first
    7 turns of the run. No paid credits were added. The deterministic
    checker re-ran the same URL the same morning and got HTTP 200
    (PASS).
  - Net result: the deterministic engine still stands at 10/10 PASS
    (5/5 links HTTP 200, re-checked 30 Nov), and the LLM loop now
    independently confirms 3 of the 5 links. The remaining gap is
    confined to this free-tier model's refusal/quota behaviour, not to
    the links or the tool wiring.
- Two setup findings from the 29 Nov run:
  1. Category subagents built by `build_category_subagents()` were
     created without a model, so they fell back to the runtime's default
     provider (echo) and parroted the prompt instead of calling their
     tool. Fixed: `build_orchestrator()` now passes its model to every
     child (`buidlproof/agent.py`). A child given a model while the
     default provider is still echo fails loudly ("Runtime model
     overrides are not supported for the echo provider") instead of
     silently echoing.
  2. The live run needs the OpenMinion config default provider set to
     openrouter first (`openminion config init --provider openrouter`,
     run from the repo directory; the shipped `.openminion` config
     defaults to echo). This matches the 28 Nov setup; without it every
     live turn fails at config resolution. The config file itself is
     local-only and not committed.

## 4. Sessions and thread continuation — WORKED

- Explicit `session_id=` at construction and per call, and `thread_id=` to
  answer a waiting confirmation, match the docs. Echo runs confirmed
  session persistence across turns.
- BuidlProof's own audit memory is file-based JSON per target, because an
  audit snapshot must outlive any single runtime session and be diffable
  outside the agent. The two mechanisms are complementary, not competing.

## 5. MemoryBundle — WORKED, found in an unexpected place

- `MemoryBundle` is a real root export, but it lives in
  `openminion.modules.memory.portability` (lazy-loaded; it does not appear
  in `dir(openminion)`). Shape: `version="memory_bundle.v1"`,
  `items: list[dict]`, `metadata: dict`.
- We export every audit snapshot as a MemoryBundle JSON next to the plain
  snapshot, so audit history can move through OpenMinion's own memory
  portability format. Covered by a unit test that parses the bundle back.

## 6. Permissions and approvals — WORKED as documented

- `run(..., approval_callback=...)` is a real parameter, and the permission
  postures (Read only, Ask, Workspace auto, Full access) are real.
- BuidlProof mirrors the same posture in its own surface: audits are
  read-only, and the one write it performs (the report) needs an explicit
  approval when the path leaves the workspace. Unit-tested both ways.

## 7. Diagnostics: doctor, verify, status, tools — WORKED, one surprise

- `openminion config init --provider echo --force`, `doctor`, `verify`,
  and `tools list` all ran. `doctor` gave useful security posture checks.
- Surprises: `openminion status` requires a subcommand (bare `status`
  errors), and in a bare echo sandbox `verify` reports `unit: fail` and
  `skills: fail` with `smoke: ok` — worth a clearer first-run message,
  because a new builder cannot tell whether their setup or the sandbox
  baseline is at fault.

## 8. Providers: OpenRouter and Cortensor Portal — CONFIG VERIFIED

- Presets introspected from the installed `setup_catalog`: `openrouter`
  (env `OPENROUTER_API_KEY`, base `https://openrouter.ai/api/v1`),
  `cortensor-portal` (env `CORTENSOR_API_KEY`, model `oss-20b`, endpoint
  `https://api.cortensor.app/v1`, OpenAI adapter), `cortensor-router`.
  This matches the docs' Cortensor provider page exactly.
- Provider selection in BuidlProof: OpenRouter gets the tool loop; Portal
  gets a no-tool summary turn only, because the hosted Portal route does
  not expose tool/function calling. Portal was not called live (no key had
  been issued to us at build time; a request to the hackathon team is
  pending in the Cortensor Discord #support channel).
- Two real bugs found by the first live OpenRouter run (28 Nov 2026):
  (1) A model string in `provider:model` form (`openrouter:openrouter/free`)
  is sent to the provider verbatim and rejected with HTTP 400; the Agent
  model must be the plain model ID, with the provider taken from config.
  (2) Bracketed IPv6 entries in `NO_PROXY` (for example `[::1]`) crash the
  gateway URL parsing with `Invalid port: ':1]'`; a plain
  `localhost,127.0.0.1` NO_PROXY avoids it. Both are recorded here as
  building-block feedback; BuidlProof's code now uses plain model IDs.

## 9. Version note

- The docs present 0.1.22 as the current public preview while PyPI already
  serves 0.1.23 and 0.1.24. We pinned `openminion==0.1.22` to match the
  hackathon brief and the docs, and recorded the difference here rather
  than silently upgrading.

## 10. Findings from our own tooling (link checking)

Two environment realities any agent doing live link checks will hit:

- httpx 0.29 crashes building proxy mounts when `NO_PROXY` contains
  bracketed IPv6 entries (`[::1]`). Fix: construct the client with
  `trust_env=False` and pass the proxy explicitly.
- Behind a TLS-intercepting egress proxy, certifi rejects every
  certificate while the OS trust store verifies fine. Fix: verify against
  `ssl.create_default_context()`, like browsers and git do. Some sites
  (DoraHacks) also answer 405 to a bare library user agent and 200 to a
  browser one; we send browser headers.
- Live links also flap: YouTube answered 200 on one audit of the same repo
  and 429 on the next. The link checker retries a transient 429/503 exactly
  once before failing a claim, and the evidence string records both codes.

## What we learned

1. The SDK's public surface is small and honest: Agent, tool, subagent,
   Handoff, MemoryBundle, and typed results cover a real application
   without reaching into internal modules.
2. Deterministic tools plus an LLM orchestrator beats either alone for
   verification work: the verdicts stay reproducible, the agent adds
   delegation and explanation.
3. Document the untested surface. "Implemented against the real signature,
   not yet run live" is a stronger submission statement than a screenshot
   of a run that never happened.
