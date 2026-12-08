# What We Learned

Environment for every finding below: Windows 11 Pro, Python 3.13, OpenMinion
0.1.25 from PyPI, Ollama on the same machine, 20 CPU threads, GeForce GTX
1060 3 GB (driver 560.94). Models: `qwen3:4b` and `qwen3:4b-instruct`
(Q4_K_M). This is the "small laptop, no cloud key" builder path. Each item
lists what happened, how to reproduce it, and what would help. Item 0 is a
new, reproducible bug; the rest are rough edges with workarounds.

## 0. The bare word "time" in a user message forces the act path (new bug)

**What happened.** An appointment reminder ("To change the time, reply to this
message or call the front desk.") took 3-9 minutes and failed twice, while
five other letters took under a minute. Telemetry showed the model's entry
decision was a normal text answer (`source_reason_code: entry_text_response`),
then `brain.decision.explicit_tool_seeded` with `tool_sequence: ["time"]`
rewrote it to an `act` decision (`reason_code: explicit_tool_sequence`). The act
turn then ran a closure judge whose reply hit the output cap, and the turn
failed closed (item 4). The agent had `tools=[]`; `time` is a runtime tool.

**Cause.** `modules/brain/bootstrap/recovery.py` seeds an act turn from
`explicit_tool_name_sequence(raw_user_input)` filtered to the time and location
tool families. `modules/brain/tools/parser/sequence.py` treats every lowercase
word that normalises to a registered tool name as an explicit request
(`_EXPLICIT_TOOL_TOKEN_RE = r"\b[a-z][a-z0-9_.-]*\b"`).

**Reproduce (no model needed).**

```python
from openminion.modules.brain.tools.parser.sequence import explicit_tool_name_sequence
explicit_tool_name_sequence("I had a great time.")             # ('time',)
explicit_tool_name_sequence("Return the overdue book on time.") # ('time',)
explicit_tool_name_sequence("Our location is Seoul.")          # ('location',)
```

End to end: `paperclerk run --no-mask` on the sample inbox; the dentist
reminder goes through `act` + `judge` instead of `respond`.

**Expected.** Only an explicit request ("use the time tool", `` `time` ``,
`tool time now`) should seed a tool sequence. Prose that merely contains the
word should keep the model's own decision.

**Impact.** Any app that passes user-written or document text through an
Agent (mail, notes, transcripts, tickets) gets slower, costlier and less
reliable turns whenever the text says "time" or "location", which is most
real text. On a local CPU model this is minutes per turn.

**Workaround in paperclerk.** `mask_tool_words()` splits only the affected
words with a zero-width space before sending and removes it again before the
evidence check (`--no-mask` turns it off). The draft upstream report is in
`docs/UPSTREAM_ISSUE_explicit_tool_word.md`.

## 1. The Ollama adapter cannot pass runtime options (num_gpu, num_ctx, keep_alive)

**What happened.** Ollama's GPU runner crashes on this card:
`llama-server process has terminated: exit status 0xc0000409 ... CUDA error:
the provided PTX was compiled with an unsupported toolchain` (HTTP 500).
The same model works on CPU (`"options": {"num_gpu": 0}` in a raw
`/api/chat` request). OpenMinion has no way to send that option: the adapter
builds `payload["options"]` only from temperature, top_p, max output tokens
and stop (`modules/llm/providers/ollama/adapter.py`, payload construction in
`OllamaProvider.complete`).

**Reproduce.** On any machine, run `tools/probe_ollama_payload.py`: the
recorded `options` contain only `temperature`.

**Workaround used.** A derived model with the options baked in:
`FROM qwen3:4b-instruct` + `PARAMETER num_gpu 0` + `PARAMETER num_ctx 8192`,
registered as `qwen3-4b-instruct-cpu` (see README).

**Suggestion.** Pass through an `options` mapping from
`providers.ollama` / `provider_config_overrides`, and `keep_alive`. Small-model
users tune `num_ctx` all the time; today every change means a new Ollama model.

## 2. Provider error text cuts off the actionable cause

**What happened.** The first SDK run raised:
`PROVIDER_ERROR: ... (ollama request failed with HTTP 500: llama-server process
has terminated: exit status 0xc0000409: The system detected an overrun of a
stack-based buffer in this application. Thi...). Please retry or switch models.`
The truncation keeps Windows' generic stack-overrun sentence and drops the end
of Ollama's message, which is the only useful part (`CUDA error: the provided
PTX was compiled with an unsupported toolchain`). "Retry" is also the wrong
advice for a deterministic crash.

**Suggestion.** When truncating provider error bodies, keep the tail (or the
last line) as well as the head, and only suggest "retry" for transient codes.

## 3. The default Ollama timeout (60 s) is too short for CPU inference, and setup cannot change it

**What happened.** On CPU, prompt processing runs at about 110-140 tokens/s.
OpenMinion's first calls carry 1.2k-2.5k prompt tokens, and some calls took
longer than 60 s. Ollama's log shows those requests ending at exactly `1m0s`
with status 500 while generation was still running; the turn then failed.
`openminion setup --provider ollama` writes `providers.ollama.timeout_seconds:
60` and has no flag for it; we edited `agents.json` to 400.

**Suggestion.** Either a larger default for the local `ollama` preset or a
`--timeout` option on `setup`, plus one line in the provider docs.

## 4. A truncated closure-judge reply surfaces as an output-validation error

**What happened.** One extraction turn went down the `act` path and finished
with a final `judge` call (2,511 prompt tokens, 115 s on CPU). The judge reply
hit the model's output cap (600 tokens at the time), was invalid JSON, and the
runtime failed closed. Telemetry shows `brain.closure_gate.invalid_structured_output`
then `brain.fail_closed.judge_invalid_output`. The application received
`AgentOutputValidationError` with text
`openminion: [act] closure judgment unavailable; turn marked unverified and stopped.`

Failing closed is right. The exception type is misleading: our own output
model was never the problem, so code that retries "invalid output" with a
stricter prompt (as paperclerk does) retries the wrong thing.

**Suggestion.** A distinct error code or exception for closure-judge failure,
and a hint when the judge reply stopped at the provider's output limit
(`completion_tokens == num_predict`).

## 5. One forced read-only tool turns a 40-second turn into a 6-minute turn

Same document, same model, same prompt text:

| Turn shape | Route | Provider calls | Input tokens | Time on CPU |
| --- | --- | --- | --- | --- |
| `forced_tools=["lookup_sender_history"]` + `output_type` | act (entry_tool_call) | 7: reflect, entry, freshness_classify, act x3, judge | 16,011 | 356 s, then failed (item 4) |
| no tools + `output_type`, history passed in the prompt, memory off | respond | 2: entry, freshness_classify | 2,355-2,865 | 38-54 s |

On hosted models the difference is cost; on a local 4B model it decides
whether the app is usable. paperclerk now computes the sender history in the
application (it owns that data anyway) and keeps tools for the turn that
really acts: filing, behind approval.

**Suggestion.** Document the route cost of `forced_tools`, or offer a
"prefetch" form where a forced READ_ONLY tool result is injected into the
first prompt without entering the act loop.

## 6. Default memory capture stores document text from a typed-output turn

**What happened.** With the default `memory_enabled: true`, a single
extraction turn on a building notice produced three `agent_inferred` fact
candidates in `memory/memory.db`, each with verbatim document text (for
example "Water tank cleaning is scheduled for 15 Dec 2026. Water will be shut
off in all units from 10:00 to 14:00 ..."). Each turn also started with a
`reflect` call (about 60 s on CPU). With memory off the same turns make two provider calls (entry, freshness_classify) and no reflect call.

For a paperwork app this is the wrong default: bills carry account numbers
and addresses, and the application already keeps its own ledger. We set
`memory_enabled: false` for the paperclerk profile; turns got faster and
nothing is captured.

**Suggestion.** A per-Agent or per-turn memory switch in the SDK
(`Agent(..., memory=False)` or a submission field), and a sentence in
`building-agentic-applications.md` that memory capture is on by default.

## 7. Small-model behaviour worth knowing

- `qwen3:4b-instruct` answered one appointment reminder with a sentence
  copied from the letter instead of JSON (the reminder contains the word
  "card"; our prompt then said "Extract the card"). Renaming the request to
  "Return only the JSON object" and one same-session retry fixed it.
- The model invented a deadline for a parcel-fee message
  (`2026-12-03T00:00:00+09:00`, "24 hours" after the send time) and called a
  payment lure a "notice". Both are exactly what `quotecheck.py` exists for: the
  date is removed because it is not written on the page, and a deterministic
  payment-lure rule (link + secret request + time pressure) overrides the
  category.

## 8. A turn with several confirmations reports only the denial

**What happened.** In the first demo run the filing turn asked for five
`file_document` calls. All five reached the approval callback; four were
approved, one (`library_overdue.txt`) was denied on purpose. On disk four files
moved. The turn result said something else:

- `final_text`: `openminion: Confirmation denied. The action was not run.`
- `metadata.tool_calls_count`: `"0"`, `llm_calls_count`: `"2"`,
  `llm_call_counts_by_purpose`: only `entry` and `freshness_classify`.

The same filing turn in the second run (one call, approved) reported
`tool_calls_count: "1"` and five LLM calls, so the counters work when nothing
is denied. Evidence: `evidence/run1_20261208T032628Z-ec865e.json`, key
`filing` (request ID prefix `b04ab2ab`), and
`evidence/run2_20261208T033122Z-0cb173.json`.

**Impact.** An app that trusts `final_text` would tell the user "nothing was
filed" while four files moved; an app that trusts `tool_calls_count` would
log zero side effects. paperclerk reads the filesystem back after the turn, so
the digest was correct, but most builders will not do that.

**Suggestion.** Return per-call confirmation outcomes in the run result
(`[{"tool": ..., "approved": true, "ran": true}, ...]`) and count confirmed
calls in `tool_calls_count`; make `final_text` summarise all of them, not the
last denial.

## What worked well

- `@tool` with no `min_scope` really is treated as a write: every
  `file_document` call reached our `approval_callback`, and a denied call left
  the file in the inbox (read back from disk after the turn).
- `output_type=` with a pydantic model, including the documented tolerance for
  one JSON object wrapped in prose.
- Telemetry (`telemetry/telemetry.db`, `chat.phase_timing`) made items 4-6
  diagnosable without guessing: per-call purpose, latency, token counts and
  the closure-gate events are all there.
- Session IDs per document plus one per batch kept every run traceable from the
  application ledger.
