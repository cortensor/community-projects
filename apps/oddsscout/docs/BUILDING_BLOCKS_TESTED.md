# Building Blocks Tested — OddsScout

Environment: OpenMinion 0.1.26 (PyPI), Python 3.12, local Ollama
qwen2.5:1.5b (and 0.5b during the spike) as the only no-credential
provider, Linux VM with shared CPU. No hosted provider / Portal access
was used, so nothing below claims anything about those paths.

## What we used

| Building block | How OddsScout uses it | Verdict |
|---|---|---|
| Agent execution | Three `Agent` turns per demo run: extract fields from an announcement, explain a pre-computed ranking, call the write tool | Works; one turn ≈ 1–3 min on this VM with a 1.5b local model |
| Models / providers | `openminion setup --provider ollama --model qwen2.5:1.5b` | Works with zero credentials; see NO_PROXY bug below |
| Tools | `@tool(dangerous=True)` `mark_entered` + `forced_tools=["mark_entered"]` | Works; the forced tool was called as requested |
| Permissions | `approval_callback(tool_name, args, approval_id) -> bool` gates the dangerous tool | Works; callback fired before the ledger write |
| Structured output | pydantic schema for extracted contest fields, validated on our side with tolerant parsing + one retry | Partially: see wrapper bug below |
| Sessions / diagnostics | `.openminion/` state written per run; we keep our own run logs in `logs/` | Present, but we did not need to read session internals for this workflow |
| Memory | Not used from the SDK; dedup state is a plain JSON ledger (`entered.json`) | Deliberate: the ledger must be inspectable and survive SDK changes |

## What worked well

- **Zero-credential local path.** `setup --list-providers` made it obvious
  Ollama is the only provider needing no API key, and setup was one
  command. For a hackathon, being able to prove a real model run without
  registering anywhere is a genuine advantage.
- **Approval gate.** Marking a contest as entered is exactly the kind of
  write that should not happen silently. `dangerous=True` +
  `approval_callback` did what the name promises: the callback received
  the tool name and args, and the write only happened after it returned
  true.
- **Retries on provider errors.** During the spike, two Ollama calls
  returned HTTP 500 at ~60 s and the runtime retried them without our
  code doing anything; the run still completed.

## Bugs and rough edges (with reproduction)

### 1. Local provider breaks on a common `NO_PROXY` shape

- Steps: set `NO_PROXY` containing bracketed IPv6 / bare IPv6 entries
  (e.g. `[::1]`), configure the Ollama provider, run any `Agent` turn.
- Expected: localhost traffic bypasses the proxy.
- Actual: `ProviderError: InvalidURL: Invalid port: ':1]'` — the
  provider HTTP client misparses the env value.
- Workaround: run with `NO_PROXY=localhost,127.0.0.1`.
- Suggestion: parse `NO_PROXY` defensively (or ignore it for loopback
  provider URLs) and surface a clearer error naming the variable.

### 2. Freshness classifier misroutes self-contained tasks

- Steps: with qwen2.5:0.5b, ask the agent to extract fields from a
  contest announcement mentioning prize pools and participants.
- Expected: extraction from the supplied text.
- Actual: the runtime's freshness classifier (the model itself) treated
  the prompt as a live-data sports/finance question and returned a
  canned refusal; no extraction happened.
- Workaround: prefix prompts with "This is a self-contained
  text-processing task. Use only the text below; no live, current, or
  external data is needed or wanted."
- Suggestion: a documented opt-out (e.g. `freshness="off"` on `Agent` or
  per-run) for batch/text-only workflows, and/or don't let a sub-1b
  classifier model veto the whole turn.

### 3. `output_type` coercion discards salvageable replies

- Steps: request structured output; model replies with the right fields
  wrapped in a single outer key: `{"contest": {...}}`.
- Expected: either unwrap, or hand the raw text back so the caller can
  repair/retry with the actual reply as context.
- Actual: coercion failed and the raw reply was discarded; from the
  caller's side the turn produced nothing usable.
- Workaround: we parse `result.text` ourselves (strip fences, unwrap a
  single nested object, validate with pydantic) and retry once with the
  validation error appended to the prompt.
- Suggestion: unwrap single-key wrappers, and always expose the raw
  reply on validation failure.

### 4. Small models invent arithmetic and attribute it to tools

- Observed (spike run 5, qwen2.5:1.5b): extraction was fully correct
  (3 paid places, 1,200 participants), but the explanation claimed
  "1/1200 = 0.833%" (true win odds: 3/1200 = 0.25%) and attributed the
  number to a tool that had not produced it.
- This is a model limitation, not an SDK bug — but the SDK could help:
  see What We Learned. Our design rule became: the model extracts and
  explains; deterministic code computes and validates every number.
- Follow-up (Day-2 demo run): even with all numbers pre-computed, the
  model's brief claimed the 4th-ranked contest (0.25%) had "the highest
  win probability ... ranked 1st". Pre-computed facts do not guarantee
  faithful prose. Fix shipped: the brief is validated against the
  ranking (must name the true top pick with its true odds), retried
  once with corrective feedback, and replaced by a deterministic
  fallback line if it fails twice (`brief_is_faithful`, unit-tested
  with the actual wrong brief).

### 5. Latency is opaque

- One `Agent` turn took 1–3 min locally (extraction run: 192 s), with
  silent gaps while provider calls retried. Nothing in the run output
  told us which phase we were in. A progress/heartbeat callback (or
  structured per-call timing in the result) would make batch agents
  much easier to operate and demo.
