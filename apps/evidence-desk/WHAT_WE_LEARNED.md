# What We Learned — actionable feedback for OpenMinion / Cortensor

Context: EvidenceDesk is a small programmatic agent (tools + typed output +
subagent reviewer + approval-gated write) built in one sitting on
`openminion==0.1.25`, tested on the echo provider and on DeepSeek V4.1 Flash
through an OpenAI-compatible gateway. A minimal repro for each numbered finding (1–9) is in `repros/`.

## The good

- The high-level `Agent` facade is genuinely pleasant: decorated tools,
  `output_type`, `session_id`, `timeout_seconds`, and `approval_callback`
  compose in ~20 lines, and context-manager cleanup just works. We never
  needed `APIRuntime`. (`forced_tools` is the exception: we ended up not
  using it in the production path at all — see improvement 1.)
- Error types are the right shape. `ProviderError`, `TurnTimeoutError`, and
  `AgentOutputValidationError` (with `raw_text`) let us build an honest
  fallback path in an afternoon: model verdict when possible, labelled
  deterministic verdict otherwise, never a silent fake.
- `result.stats` + `result.metadata` are excellent. Per-purpose LLM call
  counts turned "the turn felt slow/expensive" into exact numbers we could
  act on (pacing, retry policy).
- Provider separation is real: echo → OpenAI-compatible gateway was a config
  change, zero code changes. That is the property that will make pointing
  this at Cortensor Portal a three-env-var change
  (`EVIDENCE_DESK_BASE_URL`, `EVIDENCE_DESK_MODEL`, `EVIDENCE_DESK_API_KEY`).

## What should improve, in priority order

1. **Fix `forced_tools` + approval interaction.** Forcing a `WRITE_SAFE`
   tool silently bypasses/breaks the approval callback and returns a
   confusing "task conditions" refusal. Forcing is the documented demo path;
   approval is the documented safety path; together they must work.
2. **Make echo honest.** Echo + `forced_tools` should either simulate the
   tool call or warn loudly; echo + `output_type` should say "echo cannot
   produce structured output" instead of a schema validation error on
   echoed text. Echo is every new builder's first run — its failure modes
   teach the wrong lessons today.
3. **Subagent tool inheritance should be opt-in.** A reviewer child that
   inherits write tools by default is a footgun, and the
   `UNEXECUTABLE_TOOL_ENVELOPE` blocked reply gives the caller nothing to
   recover with. Default `tools=[]`, document inheritance explicitly.
4. **Document `approval_callback`'s signature** `(tool_name, args, approval_id) -> bool`
   in the quickstart capability map, with a deny example. We had to probe it.
5. **Give programmatic users a lean mode.** Captured `result.stats` from
   our real-model demo: verdict turns 3 LLM calls / 8.7–9.9k input
   tokens, reviewer turns 3 calls / 5.7–5.9k, and the packet step
   **14 LLM calls, 43.9k input tokens, ~111 seconds** to write one small
   file. That is heavy for SDK embedding and brutal on rate-limited
   tiers (10 req/min ⇒ ~2 turns/min). A documented way to disable
   freshness/reflect phases for simple tool+typed-output agents, plus
   pacing guidance in the quickstart, would help every hackathon builder.
6. **Keep runtime markup out of `result.text`.** The `"<agent>: "` prefix
   and occasional `<confident_complete/>` / `<session_work_summary>` blocks
   belong to chat surfaces. Programmatic results should be clean, or offer
   `result.clean_text`.
7. **Clarify config `name`.** Either treat `agents.<id>.name` as a display
   name or document that it must equal the profile key; the current
   `UnknownProfileError` sends builders hunting in the wrong place.
8. **Typed-output routing should not hijack on the word "Approve".**
   Policy-confirmation detection needs to know a structured-output turn is
   not an action request.

## Design lesson from our side

Deterministic grounding + model synthesis beat model-only verification:
exact quotes/offsets, figure checks, freshness, and duplicate detection are
computed in plain Python and stay authoritative; the model judges and
explains on top, its quotes are re-verified, and a subagent reviews the
result. OpenMinion made that layering easy — but the turn structure
matters: injecting the grounding bundle into one typed-output turn
recorded `tool_calls: 0`, and combining tool calls with `output_type` in
one turn produced markdown / wrong-shape JSON. Splitting gathering
(read-only tools, prompt with no source text; captured
`tool_calls: 2` per claim) from typed synthesis in the same session is
what worked. That composition is the strongest argument for the SDK we
can make, and it is exactly the shape verifiable-agent workflows on
Cortensor will need.
