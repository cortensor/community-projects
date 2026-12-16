# Building Blocks Tested, and What We Learned

Environment for every measurement below: satira-twin, a 2-core,
3.8 GB RAM Ubuntu 24.04 server, Python 3.12.3, `openminion==0.1.25`
from PyPI, local Ollama with qwen2.5:1.5b (986 MB) unless a finding
says otherwise. Probe scripts are in `examples/`. Numbers are measured,
not estimated. Dates: 2026-12-16.

## Blocks exercised

| Block | How | Result |
|---|---|---|
| Agent execution | Two-phase runs, evidence then brief | Works, see timing finding |
| Tools | `@tool(min_scope="READ_ONLY", idempotent=True)`, three tools | Works on the act route, see finding 2 |
| Permissions | `approval_callback(tool_name, args, approval_id)` | Wired, read-only allowed, rest denied on record. Callback never fired in our runs because read-only tools are pre-approved by policy |
| Sessions | Explicit `session_id`, shared across phases, optional keep-session | Works, ids reported on results |
| Memory | Ledger search tool over prior receipts, plus session continuity | Works at app level. SDK memory bundles not exercised |
| Tasks | One repeatable triage workflow, CLI and web | Works |
| Delegation | `subagent()` bounded risk reviewer, optional toggle | Proven: review replied in 37s inside a 153.1s run, risk filed on the receipt |
| Diagnostics | `run_stream` deltas, `AgentRunResult.stats`, `doctor` and provider listing | Partial, see findings 5 and 6 |
| Models and providers | Ollama live, echo, Pollinations, Cortensor presets by config | See findings 7 and 8 |
| Typed output | `output_type` with Pydantic, evidence and brief | Fails validation on a 1.5B model, raw text preserved, see finding 3 |
| Errors | `ProviderError`, `TurnTimeoutError` caught and surfaced | Both observed live |

Not exercised: handoffs between named agents, skills, scheduling, MCP,
memory bundles, `APIRuntime.submit_turn` streaming, Cortensor Portal
and Router live calls (no key, access is coordinated by the team),
Gemma4.

## Findings, with repro

### 1. One trivial tool run costs 8 model calls and 16k input tokens

Quickstart-shaped probe, one forced `lookup_order` tool, one-sentence
answer: 78.9s wall on the local 1.5B model, `llm_calls: 8`,
`input_tokens: 16221`, `output_tokens: 441`, `tool_calls: 1`. The tool
argument was correct and the answer was right. Direct Ollama generation
of the same sentence takes 0.64s, so the cost is the runtime loop:
DECIDE, act loop, closure gate, respond. A repeat run took 71.1s and
ended with `[act] closure judgment unavailable; turn marked unverified
and stopped`, after the tool had already executed.

Ask: a documented lightweight profile for small local models, or
per-phase call and token accounting in stats so builders can see where
the calls go. Right now stats are totals only.

### 2. Without output_type, forced_tools may never fire

Same agent, same tools, same ticket, two variants. Without
`output_type`, the runtime takes a respond route: `llm_calls: 3`,
`tool_calls: 0`, a fluent brief written from the ticket alone, and
`forced_tools=["search_ledger", "extract_signals"]` silently not
enforced. This repeated across six phrasings (descriptive ticket,
imperative, ticket in instructions, short action message, run and
run_stream). With `output_type` set, the act route runs and the forced
tool executes with a sensible argument.

This shaped our design: phase A always sets a typed evidence schema,
partly as a routing lever. That is a workaround, not a feature.

Ask: either enforce `forced_tools` on every route, or fail loudly, or
document that forced tools only bind on the act route and how routing
is decided. A builder who trusts forced_tools for an audit trail, as
we nearly did, ships receipts with no tool calls and no warning.

### 3. Typed output on a small model fails validation, raw text saved

With qwen2.5:1.5b, every `output_type` run ended in
`AgentOutputValidationError`. The model writes prose about the tool
result instead of JSON matching the schema. Credit where due:
`exc.raw_text` preserves the full reply, so our labelled fallback
parses that instead of losing the run. But the exception carries no
stats, run id, or session facts, so a receipt for a validation-failed
phase cannot report its model calls. Our stats undercount for exactly
the runs that cost the most.

Ask: attach the partial `AgentRunResult` facts (stats, run_id,
session_id) to `AgentOutputValidationError`.

### 4. Freshness guardrail misfires on internal tickets

Ticket text mentioning orders, merchants, and a dollar amount was
refused three times with variants of: "I couldn't provide a grounded
current finance answer because Missing live-data evidence for a
freshness-sensitive answer." Sports, finance, and shopping variants all
appeared for the same operations ticket. The workaround that worked:
framing the message as "internal operations ticket, not a request for
current external information, use only the ticket and tool results".

Ask: a documented way for an embedding app to declare a turn
non-freshness-sensitive, or a config switch for the guardrail. An
operations agent should not need prompt incantations to discuss its
own tickets.

### 5. run_stream deltas are phase labels, duplicated, no token text

`on_delta` delivered `PhaseStatus` objects (label, source_phase,
route) and dict events (`tool_started`, `tool_completed`,
`budget_event`). Useful for a live log, which we built. But phase
labels repeat verbatim several times per phase, and no assistant text
streams. The docs do say run_stream is progress callbacks, not a token
generator, so this is a documentation-versus-expectation gap more
than a bug. Dedupe on the SDK side would help every UI.

### 6. Small things that cost time

- Answers arrive prefixed with `openminion: `, including inside
  `AgentOutputValidationError.raw_text`. Every consumer must strip it.
  A `result.text` that is the model's text, with the prefix only in
  console delivery, would be cleaner.
- Echo provider stats report `llm_calls: 4` for one echo turn. If echo
  makes no model call, the count misleads diagnostics.
- The generated `agents.json` from `config init` is several hundred
  lines. A minimal hand-written config (agents, providers,
  default_agent) works fine, which we use, but the quickstart does not
  say so. Documenting the minimal shape would help embedding apps.
- `openminion setup --list-providers --json` is excellent and was our
  source of truth for presets, including both Cortensor routes.
- Tool argument quality on a 1.5B model is mixed: one run searched
  with plain keywords as instructed, another invented a query syntax
  (`{ error == 'WH-502' AND merchant IN (...) }`). Tool descriptions
  saying "plain keywords" helped but did not guarantee it.

### 7. Provider routes: what is proven and what is not

- Ollama: proven end to end, the demo route. No key, reproducible.
- Echo: proven for wiring, correctly documented as not a model.
- Pollinations zero-key OpenAI-compatible endpoint
  (`https://text.pollinations.ai/v1`, model `openai-fast`): a single
  chat completion works anonymously, but the anonymous tier allows
  about one reply per 45 seconds per network. An agent run making
  3 to 8 model calls hits HTTP 402 mid-run, surfaced cleanly as
  `ProviderError` with the provider message. Kept in the app as a
  documented experiment, not a demo route.
- Cortensor Portal (`cortensor-portal`, oss-20b,
  https://api.cortensor.app/v1) and Router (`cortensor-router`,
  gpt-oss-20b): presets read from the installed SDK, config generation
  unit-tested, live calls not exercised because we hold no
  `CORTENSOR_API_KEY` and Portal access is coordinated by the team.
  The brief says participants without access will not be penalized;
  we would still like a key to close this gap before judging ends.

### 8. Timing budget for a real workflow

Full two-phase run, sample ticket, local 1.5B: 150 to 232s wall across five filed runs on a shared 2-core server,
one tool call on record each, duplicate detection working: later
runs found 2 and 3 related prior receipts through search_ledger. That is usable for triage and too slow for
interactive chat. A stronger hosted model through Portal, OpenRouter,
or OpenAI should cut this sharply; the route switch is one dropdown
because provider config is cleanly separated from agent code. That
separation is the SDK design choice we would keep unchanged.

## What we learned, in one paragraph

OpenMinion's public surface is small and learnable in an afternoon:
Agent, tool, subagent, three exception types. The hard part is not
the API, it is the runtime behaviour behind it: routing decides
whether tools run at all, the loop multiplies model calls, and a
freshness guardrail can refuse ordinary internal work. None of that
is visible from the quickstart. Builders on small local models need
the routing rules, a lightweight profile, and stats that survive
validation failures. With those three, this SDK would be easy to
recommend for exactly the auditable-agent work Cortensor is building
toward.
