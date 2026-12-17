# Building Blocks Tested — BriefAgent

Tested on OpenMinion SDK 0.1.24 (Python), real model-backed runs, no mocks.

## What we used

- `@tool` Python functions with native model tool calls: `search_web`,
  `fetch_url`, `save_brief`, `list_briefs`.
- `Agent(...)` construction + `agent.run(prompt)`, session handling,
  approval callback gating the single write tool (`save_brief`).
- `agents.json` provider presets + `provider_config_overrides`
  (`api_key_env`, `base_url`, `model`, `timeout_seconds`,
  `tool_call_strategy: hybrid`) for one-command provider switching,
  including the `cortensor-portal` preset (`api.cortensor.app/v1`, `oss-20b`).
- `openminion status readiness` (search_fetch/browser/memory/task_cron).
- Cortensor hosted gateway: `GET https://api.cortensor.app/health` = 200;
  `/v1/models` = 401 without a Portal-issued key, as expected.

## What worked

- Live pytest suite: 5 passed in 25.01s (29 Nov 2026).
- Two end-to-end briefs saved with per-fact URL citations (see `examples/`).
- Provider switching across three free lanes plus the key-ready Cortensor
  preset, same code path.
- The agent honestly reports unverifiable facts instead of inventing them.

## What did not work / rough edges found

1. **Reasoning-model stalls on freshness-sensitive topics.** With a reasoning
   model, "Cortensor Hackathon #5" produced zero tool calls in 10+ minutes,
   twice; the same topic on a non-reasoning model completed end-to-end.
   Mechanism: the freshness verifier rejects answers without structured,
   dated tool evidence, and the closure guard loops the turn until the time
   budget dies. Hypothesis: structured-output parsing in the decide step is
   sensitive to reasoning traces when freshness obligations are present.
2. **Preset ids are not runtime provider ids.** Agents must use the runtime
   provider (`openai`) with overrides; using preset ids directly fails.
3. **httpx breaks on bracketed IPv6 in `NO_PROXY`** (`Invalid port: ':1]'`).
   Workaround in `run.sh`: strip bracketed entries.
4. **Session ids containing `#`** broke memory scope; slugify session ids and
   use a fresh timestamped session per run (a reused session reloads an
   exhausted token budget).
5. **Default 100k token budget is too small** for search+fetch+synthesize;
   raised to 400k in `run.sh`. Fetch default trimmed 8000 -> 5000 chars.
6. **Search loops** (8 searches, 0 fetches) needed deterministic guardrails:
   search max 1 success, fetch max 5, plus instruction tightening.
7. **Cortensor Portal frontend was unreachable from our VM** and direct
   router trial routes hung (240-420s timeouts, 0 tasks processed in 24h),
   so native inference could not be exercised without a Portal key. This is
   reported as a finding, not faked as working. Portal is optional for
   qualification per the official docs.
