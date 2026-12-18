# Building Blocks Tested

Environment: `openminion==0.1.27` (PyPI), Python 3.12, Groq provider on the
free tier (`openai/gpt-oss-120b` unless noted). Tested 2026-12-19. Only
things actually run are claimed; failures are reported as found.

## Agent execution — works
`from openminion.api.agent import Agent`, one `agent.run(note)` turn per
sales note, real model-backed parse end to end. A messy Indonesian note
(`kopinya tiga ya, mie gorengnya dua, Budi ngutang lima ribu, gorengan
sepuluh`) parsed correctly: 1 LLM call, 1,949 input / 377 output tokens,
~19s. `run.stats` (llm_calls, tokens, duration) is genuinely useful and we
surface it to the user.

## Models / providers — works, with rough edges
- `openminion config init --provider groq` scaffolds a full config;
  `api_key_env` indirection (`GROQ_API_KEY`) keeps secrets out of the file.
- **Default Groq model is stale**: the generated config defaults to
  `llama-3.3-70b-versatile`, which our Groq key cannot call (not in its
  model list). We had to override to `openai/gpt-oss-120b` by hand-editing
  JSON. A `config init` that validates the model against the provider, or a
  clearer error, would save every new builder this step.
- **Turn payload vs free-tier limits**: `openminion run` (CLI, default
  toolset) failed with Groq HTTP 413 "Request too large … tokens per
  minute" on both `gpt-oss-20b` and `gpt-oss-120b` free tier, even for
  "reply READY" and even with `--no-context`. The typed `Agent` API with
  `tools=[]` fits (~1.9k input tokens). Builders on free tiers need the
  minimal path documented; the default CLI turn is too heavy for them.
- **Proxy env fragility**: with `all_proxy`/`NO_PROXY` set (IPv6 entries,
  common in sandboxed CI), every provider call died with
  `InvalidURL: Invalid port: ':1]'` from httpx's proxy parsing. Unsetting
  those vars fixed it. The error message gives no hint that proxy env is
  the cause.

## Tools + permissions — executed, turn did not close cleanly
A `@tool` price-lookup function:
- Without `min_scope`, the action policy correctly demanded confirmation
  ("Policy confirm … reply yes or no") — good default, but in a
  non-interactive `Agent.run()` the confirmation text simply becomes the
  reply; there is no exception or structured "approval needed" result.
- With `@tool(min_scope="READ_ONLY", idempotent=True)` the tool ran
  (stats: `tool_calls=2, tool_errors=0`) but the turn then ended with
  `[act] closure judgment unavailable; turn marked unverified and stopped`
  and **no answer text** (5 LLM calls, 11,085 input tokens). We could not
  get a clean tool-using turn on this model/config, so the shipped agent
  uses `tools=[]` and prices locally. The decorator docstring explaining
  scope classification is excellent; the closure-judge failure mode is not.

## Typed output (`output_type`) — did not work for us
`Agent(output_type=Ledger)` (pydantic) raised `AgentOutputValidationError`
because the reply was prose/DSL (`respond(answer="READY", ...)`,
policy text), not JSON. Coercion appears to require the model to emit bare
JSON with no runtime wrapping; on this provider it never did. We parse JSON
tolerantly ourselves instead.

## Sessions — works
`sessions list` shows each agent run persisted with turn counts and status;
config-relative storage (`.openminion/state/openminion.db`) worked without
setup.

## Diagnostics — works, noisy
`openminion doctor` produced a useful security posture report (0 critical,
1 warn) but preceded it with ~40 INFO lines of tool-bootstrap logging on
stdout. `config export` correctly strips/redacts every provider key and
annotates which env var to set — exactly right for sharing configs.

## Memory — could not exercise
`openminion memory blocks list` exits with
`--sqlite <path> is required when no factory override is set`. No hint where
the default DB lives or how to point at the one sessions use, so memory
blocks went untested.

## Echo provider — works
`config init --provider echo` + `openminion run "halo warung"` echoes the
prompt offline. Handy for wiring tests; obviously not a model substitute.

## Not tested
Portal / Gemma4 (no access in build environment), delegation/handoffs,
skills, scheduling/cron, MCP, A2A, channels. Not claimed anywhere.
