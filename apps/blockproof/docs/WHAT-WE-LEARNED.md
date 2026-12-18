# What We Learned

1. Evidence beats transcripts. Recording tool calls inside the tool body is
   the single most useful pattern we found. Every agent demo should be able
   to answer "did the tool actually run, with what arguments" without
   trusting model text. A first-class run-scoped tool-call log in
   `AgentRunResult` would make this pattern trivial for every builder.
2. Deterministic checkers change builder behavior. Once tasks had exact
   pass conditions, weak prompts and vague instructions stopped passing.
   Shipping a small official task suite with the SDK would raise demo
   quality across the whole hackathon.
3. Session semantics need one clear page. Same `session_id`, new `Agent`
   instance, no recall in our run. Builders will assume resume works
   because the parameter exists. Document the exact contract, or make
   cross-instance resume work.
4. Proxy environment parsing is a real onboarding cliff. The
   `InvalidURL: Invalid port: ':1]'` failure came from a standard
   `no_proxy` value, not from our endpoint. Corporate and sandboxed
   environments export these values by default.
5. Zero-key endpoints are a real builder path. Free and local
   OpenAI-compatible endpoints should not need a dummy credential to pass
   setup. One flag would remove a confusing first-run failure.
6. Echo is valuable and should be labeled louder. It is perfect for CI,
   and dangerous as demo evidence. Mark non-model runs in result metadata.
7. Portal access coordination is the biggest unknown for new builders.
   The docs are honest that Portal is optional, which helped. A public
   read-only Portal demo key with tight rate limits would let every
   submission show Cortensor-backed inference without manual coordination.

8. Delegation can still be graded. Handoff and subagent tasks looked
   ungradeable until the recorder lived inside the delegated tool itself.
   Attribution survives delegation when evidence is recorded at the tool,
   not reconstructed from transcripts.
9. Rate limits are a product surface. A builder on a free tier hits
   input-token-per-minute limits mid-suite and sees timeouts, not a clear
   budget message. A documented pacing knob in the quickstart would save
   every hackathon team the same debugging hour.

10. Session continuity has a switch. A shared `session_id` recalled
    nothing; `resume=True` on the second turn recalled the code word
    exactly. Builders will assume the id is enough. The quickstart should
    show resume in the first session example.
11. Models answer lookup questions from memory when the answer looks
    guessable. Forcing the tool for evidence tasks, and recording calls
    inside the tool, turned a silent wrong answer into a visible failure.
12. Forced tools must be forced by name. In 0.1.27 `forced_tools` is a list
    of strings, and passing tool objects failed silently in our harness.
    The signature was the documentation that mattered, and reading the
    installed package beat guessing from the parameter name.
13. Make evidence unguessable. A token that exists only in a tool result
    separates a real lookup from a confident memory answer better than any
    prompt instruction to use the tool.


## Iteration two findings, 17 Dec 2026

- forced_tools takes tool names as strings. Passing tool objects never
  matches a registered name, so forced tasks could answer from memory with
  zero recorded calls.
- Guessable lookup answers prove nothing. Record tasks now require citing
  an unguessable token that only lookup_record returns, with the exact
  recorded call checked outside the model.
- The generated delegate tool transfer_to_release_checker is classified as
  a write with unknown reversibility. The default action policy asks for
  confirmation, so the peer never runs in a headless harness. A narrow
  auto rule for that one tool name fixes it; every other tool keeps the
  operator policy.
- Replies arrive prefixed with "openminion: ". Structured output checks
  strip that runtime prefix before parsing one bare JSON object.
- Qwen4-35B-A3B via NVIDIA NIM, OpenMinion 0.1.27: gap subset 5/5 twice,
  full suite 12/12, SDK probes 4/4. Tests: 26 passed.
