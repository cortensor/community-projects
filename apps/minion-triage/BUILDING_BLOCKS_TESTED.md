# Building Blocks Tested

Which OpenMinion 0.1 (SDK 0.1.25) building blocks MinionTriage exercises,
how, and what we observed. "Verified" means exercised in a live run against
a real model, not just read in the docs.

## Agent facade (`openminion.Agent`) — verified

- Context-manager lifecycle, `agent.run(...)` with per-run
  `timeout_seconds`, `result.output` / `result.text` / `result.run_id`.
- One workflow = several Agent runs sharing a session id (fetch / classify
  / save), which keeps the SDK's session store treating them as one
  workflow.

## Tools (`@tool`) — verified

- `fetch_open_issues`: `min_scope="READ_ONLY"`, `idempotent=True`, plain
  GitHub REST. The tool contract (scope + idempotency metadata) is exactly
  what a read-only data source wants.
- `save_triage_report`: default write scope, invoked only through an
  `approval_callback`. The approval gate fired in every live run and the
  decision (approve with `--yes`, prompt with `--interactive`) was honored
  before any bytes were written.

## Forced tools (`forced_tools`) — verified

- Pinning the fetch step's first action to `fetch_open_issues` removed the
  "model explains what it would do instead of doing it" failure mode
  entirely. For single-purpose steps this is the right default.

## Structured output (`output_type=` + Pydantic) — verified, with caveats

- `AgentOutputValidationError` carries `raw_text` and the Pydantic error,
  which makes a feed-the-error-back retry loop easy to build (we do).
- Caveat: the facade does **not** send the output schema to the model.
  The caller's instructions must spell out the exact field names and enum
  values, or the model invents a plausible-but-wrong schema. Once the
  schema is in the instructions, validation passes reliably.
- Under the hood the runtime asks the model to call a `submit_output`
  tool whose `final_answer` string is then coerced. `_coerce_output`'s
  balanced-JSON extraction recovers answers wrapped in light prose.

## Provider configuration (agent profiles) — verified

- JSON profiles with `provider` / `model` / per-profile timeout and
  `brain_turn_timeout_seconds` overrides work as documented.
- Three timeout layers exist and all three matter: provider
  `timeout_seconds`, the `OPENMINION_TURN_TIMEOUT_SECONDS` ingress env
  var, and the profile's brain turn budget (default 300 s). Slow free
  providers need all three raised consistently.

## llmctl provider plugins (`llmctl.providers` entry points) — partially blocked

- We implemented a Gemini provider plugin (`gemini_provider.py`) and
  registered it via the `llmctl.providers` entry-point group. The plugin
  **registers and loads**, but an agent profile cannot select it: the
  runtime factory's provider allow-list (`SUPPORTED_PROVIDERS`) is
  hard-coded, and profile `provider_config_overrides` rejects unknown
  providers. Net effect: custom providers are discoverable but not
  selectable. Our workaround is an OpenAI-compatible shim
  (`tools/gemini_shim.py`) in front of the `openai` provider. Details in
  WHAT_WE_LEARNED.md — this is our main piece of upstream feedback.

## Sessions & state — verified

- Session state, memory and lessons accumulate in the data root
  (`OPENMINION_DATA_ROOT`) and are injected into later prompts. For a
  batch tool this is a liability (prompt bloat, cross-run contamination),
  so the CLI isolates each run in a fresh temporary data root by default
  and offers `--state-dir` to opt into persistence.

## What we did not use

- `CronScheduler`, memory tools, browser/search tool families: out of
  scope for a batch triage CLI. The roadmap item for scheduled digests
  would exercise `CronScheduler` next.
