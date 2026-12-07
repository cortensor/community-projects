# What We Learned: product feedback for OpenMinion

Notes from building MinionTest on `openminion==0.1.25` over several iterations, measured with a benchmark
(`bench/SUMMARY.md`). Each item links to a reproducible finding in [`FINDINGS.md`](FINDINGS.md).
Ordered by how much time it cost us, which is also roughly what a new SDK user will hit first.

## 1. Silent truncation was the biggest time sink: make limits loud

Two hard-coded limits silently decided whether our agent worked:

- `Agent(instructions=...)` is cut at **~600–900 chars**, depending on the internal phase ([F11](FINDINGS.md#f11));
- every tool result string is cut at **1200 chars** ([F12](FINDINGS.md#f12)).

Neither produces a warning, and the model fills the gap by inventing plausible data (test names that do not
exist, a "secret word" it never saw) and then reports success. We only found the cause by capturing the HTTP
request bodies ourselves.

**Asks:**
- Emit a `WARNING` (and a `result.metadata` flag) whenever developer-provided text is truncated.
- Keep developer `instructions` out of the identity budget, or raise its cap to something a real system prompt fits in.
- Document both limits next to `Agent(instructions=...)` and `@tool`, and make them configurable.
- Ship a supported "show me the exact prompt" switch (we had to monkey-patch `httpx` to get `--dump-http`).

## 2. The hidden task-context contract should fail open, not closed

On the first turn the SDK asks the model for a `task_update` sidecar whose JSON schema says `objective` is
optional, while the validator requires it for `start` ([F5](FINDINGS.md#f5)). With Groq `gpt-oss-120b` this
aborted **2–4 of every 5** fresh sessions. The run was still reported as `completed`, with a clarification
question returned as the answer.

**Asks:**
- Make the schema match the validator (conditional `required`).
- If the sidecar is invalid on a first turn, fall back to the verbatim seed, which is already the behaviour when the
  sidecar is absent.
- Accept whitespace-normalized quotes (long multi-line user messages failed 11/15).
- Return `run_state="needs_clarification"` with a reason code instead of `completed`.

One sentence in our instructions ("always set objective") was enough for **0 refusals in all 40 benchmark
runs** (OpenAI gpt-4.1-mini). Without it we saw 60–80% refusals on Groq. These are different providers, so it
is not a controlled comparison, but it suggests the fix is cheap.

## 3. Let developers state "done" and trust tool results over prose

In a single multi-step `Agent.run`, the loop often ended (`model_final`) before the tool we required, and once
claimed "All tests passed" when they had not ([F9](FINDINGS.md#f9)). `output_type` only parses the final prose,
so a markdown answer threw away a whole run ([F8](FINDINGS.md#f8)).

What worked for us was **short single-purpose steps, with code checking each step's side effect**. The SDK
could make that native:

**Asks:**
- A completion contract, e.g. `Agent(require_tools=["submit_verdicts"])`, that the closure judge enforces.
- `output_type` backed by native structured output or a forced final tool, with one automatic re-ask on
  validation failure.
- Typed run states for internal failures such as `closure judgment unavailable` ([F10](FINDINGS.md#f10)),
  never as answer text.

## 4. Cost and rate limits: one `Agent.run` is ~7 LLM calls

A one-tool step made 7 calls (entry, freshness classifier, act ×2–4, judge, memory capture), each carrying
~3k tokens of SDK context. On Groq's free tier (8k TPM) that means `RATE_LIMITED` mid-turn, after the human had
already approved a write ([F7](FINDINGS.md#f7)).

**Asks:**
- Honor `retry-after` with a bounded wait.
- Offer a lean mode that skips freshness classification and memory capture for tool-only workflows.
- Report per-run cost up front in `result.metadata` (it is there, but undocumented).

## 5. Small fixes with outsized first-impression impact

- `setup`'s Groq preset recommends a model that returns 404, and the config is written anyway ([F1](FINDINGS.md#f1)).
  Validate against `GET /models`.
- `doctor --check-turn` retries that 404 nine times ([F2](FINDINGS.md#f2)), and prints ~70 INFO lines first
  ([F3](FINDINGS.md#f3)).
- `result.text` starts with `"openminion: "` ([F4](FINDINGS.md#f4)), which breaks JSON parsing.
- Provider errors include the Groq organization id ([F6](FINDINGS.md#f6)), which then shows up in recorded demos.

## What we would keep exactly as is

- **`@tool` scopes + `approval_callback`**: a bare `@tool` is a write and needs approval, while
  `READ_ONLY` tools do not. This made human-in-the-loop trivial and safe by default.
- **Provider switching via `setup`**: Groq → OpenAI with zero code changes.
- **The local SQLite state** (`events`, `messages`, `tool_calls_cumulative`, `llm_call_counts_by_purpose`).
  It made every root-cause analysis here possible. Please document it as a debugging surface.

## Advice for the next builder

1. Keep `instructions` under ~550 chars and tool results under ~1100. Add a unit test for both.
2. Keep each user message to one short line, and serve data through read-only tools.
3. Split multi-step work into short `Agent.run` steps and verify each one in code.
4. Never trust the final text for facts; trust tool side effects.
5. Measure with an oracle. Without it, two of our "improvements" would have looked better than they were.
