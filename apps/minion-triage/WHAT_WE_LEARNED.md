# What We Learned — product feedback for OpenMinion and Cortensor

Written from the runs in this repository (OpenMinion `0.1.25`). Each item says
what we hit, why it matters for a builder, and the smallest change that would
have helped. Details and evidence: `docs/BUILDING_BLOCKS.md`.

## P0 — a turn should cost one model call per step, not eight

**Hit:** one SDK turn that calls a single tool used **eight** provider calls
(`entry`, `act`×3, `freshness_classify`×2, `judge`, `reflect`). A plain text turn
used four. On a metered key that is an 8× bill for one useful action; on any
key-less or low-quota endpoint it makes an SDK turn impossible (45 s between
replies × 8 = 6 min).

**Change that would help**

1. Fold `freshness_classify` into the entry call, or make it opt-in per agent.
2. Give `act` a bounded tool loop that does not re-send the identical prompt
   when the tool result is unchanged.
3. Make `judge`/`reflect` configurable per agent profile (a `housekeeping: minimal`
   profile would be enough for deterministic workflows), and expose the count up
   front: `openminion doctor --estimate-turn <agent>`.

**Why it matters to Cortensor:** Portal is deployed on shared node capacity. A
runtime that spends 7 of 8 calls on routing housekeeping is expensive for the
network and slow for the builder.

## P0 — the default SDK surface should not be 106 tools

**Hit:** `Agent(config_path=..., session_id=...)` without `tools=` sent **47.2 KB**
of tool schema in the first request; `tools=[]` sent 11.0 KB. There is no
`allowed_tools` on `Agent.run()` although `APIRuntime.submit_turn()` documents
one, so an SDK author has no per-turn allowlist.

**Change that would help**

1. Default an SDK-created agent to *no* tools (the application decides), or
   default to the tools the caller passed plus nothing else.
2. Add `allowed_tools=` / `forced_tools=` to `Agent.run()` to match the
   submitted-turn contract.
3. Fail fast with `prompt_too_large` before the provider call when the request
   exceeds the provider's published limit (see F-02).

## P1 — a failed judge should not delete a finished answer

**Hit:** after a tool executed (and after the operator approved a label change),
the closure judge's own call failed and the turn body became:

> `[act] closure judgment unavailable; turn marked unverified and stopped. Inspect the closure judge before retrying; earlier tool side effects may exist.`

The model's actual answer was dropped, the tool side effect remained, and the
caller got prose instead of an error type.

**Change that would help:** return the last successful final answer with
`run_state="unverified"` and a structured `closure_error`, and add
`result.metadata["executed_tools"]` so an application can see what already
happened before it retries. Retrying blind is the dangerous path.

## P1 — honour `Retry-After`, and honour the retry budget

**Hit:** a 402 answered `Retry after 33s`; the runtime sent **nine** identical
requests within 12 seconds, then gave up. `provider_retry_max_attempts: 3` did
not bound it. A 413 was retried three times without changing the request.

**Change that would help:** exponential backoff seeded from `Retry-After`;
no retry for 4xx that cannot succeed on replay (413/400/401/403); one log line
per attempt with the reason.

## P1 — keep runtime bookkeeping out of the model prompt

**Hit:** tool schemas sent to the model carried
`"metadata_complete": false, "metadata_warnings": ["missing_capability_tags",
"missing_feasibility_descriptors"]`, and a 9,248-character `decide` contract
preceded every tool turn, including turns with one deterministic tool call.

**Change that would help:** send the model `{name, description, parameters}`
only; keep warnings in doctor output. Trim the decide contract to the profile
in use (`workflow` vs `chat`).

## P2 — the typed-output contract needs a clean text channel

**Hit:** `AgentRunResult.text` is `"openminion: <answer>"` for a chat agent, and
structured output validates that prefixed string. When the runtime substitutes a
diagnostic, `AgentOutputValidationError` shows a truncated 40-character excerpt
(`'openminion: [act] closur…side effects may exist.'`) instead of the raw reply.

**Change that would help:** expose `result.answer` (unprefixed) next to
`result.text`, and include `raw_text` in full on the exception (it is already a
field — the message just truncates it).

## P2 — memory and session recall across processes

**Hit:** a 31-message session persisted correctly, but a later process on the
same session id was told nothing about it and answered *"I can't reliably
identify which issue I marked as the top priority"*. `memctl` then rejected
`--scope session` with `invalid scope: 'session'` (no list of valid values).

**Change that would help:** document the recall switch
(`runtime.memory_dynamic_retrieval_enabled` / `memory_capsule_strategy`) in the
session page of the docs, include the last N messages by default with a stated
budget, and list valid scopes in the `memctl` error.

## P2 — packaging: `sessctl` needs `web3`

**Hit:** `sessctl list` on a default install:

```
ModuleNotFoundError: No module named 'web3'
  openminion/tools/blockchain/resolution.py:10
```

**Change that would help:** import the blockchain helpers lazily inside the
command that needs them, or declare the extra in the console-script dependency
group. A default install should be able to list sessions.

## What we would tell the next builder

- Start with `tools=[]` or an explicit tool list, `tool_call_strategy: native`,
  and a small `instructions` string. Budget the prompt before you write features.
- Treat `result.text` as display text, not as data. Parse structured data from
  `result.output` and always keep a deterministic renderer (`render.py` here) so
  a model hiccup cannot corrupt the artifact.
- Keep your own ledger for "what did I already do" (`state/seen.json`); memory
  records today are routing telemetry, not business state.
- Put the approval policy in the application, not the prompt: the runtime's
  `approval_callback` is the one place that reliably blocks a write.

## Portal / Gemma4

Portal access was not available to this builder during the hackathon window, so
the live runs used `gpt-oss-20b` over an OpenAI-compatible gateway — the same
model family as Portal's `oss-20b` preset, which is why the preset id was chosen.
The `cortensor-portal` and `cortensor-router` presets are present in
`openminion setup --list-providers` and need only `CORTENSOR_API_KEY`; no code
change is required to move this project onto Portal, and `docs/DEMO_SCRIPT.md`
notes the one-line switch. If access becomes available, the same `--mode tools`
run (8 calls, ~40 s on Portal) should replace the inline demo.
