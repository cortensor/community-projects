# Bug-Report Drafts for the Hackathon Bonus Path

The bonus requires: report → team acknowledgment → substantive fix PR.
File these as GitHub issues on `openminion/openminion` early so the
acknowledgment clock starts; do not open fix PRs until a maintainer
confirms scope. (Prepared during the RegimeDesk build; full context in
`BUILDING_BLOCKS_TESTED.md`.)

---

## Issue 1 — Approval denial surfaces as AgentOutputValidationError

**Title:** `[0.1.25] approval_callback denial raises AgentOutputValidationError with runtime text as raw_text`

**Body:**

Environment: OpenMinion 0.1.25 (PyPI), Python 3.12.3, Linux. Found
while building RegimeDesk for Cortensor Hackathon #5.

When an `approval_callback` returns `False` for a gated write tool,
`Agent.run` raises `AgentOutputValidationError` whose `raw_text` is the
runtime's own sentence:

```
openminion: Confirmation denied. The action was not run.
```

and the run `stats` are empty. A caller cannot distinguish "the
operator denied approval" (a successful safety outcome) from "the
model produced invalid structured output" (a defect) without
string-matching `raw_text`.

Reproduction:
1. Register a `WRITE_SAFE`, non-idempotent `@tool`.
2. Run an `Agent` with `output_type` set and
   `approval_callback=lambda *a: False`.
3. Have the model call the write tool.
4. Observe `AgentOutputValidationError` with the text above.

Expected: a typed signal for approval denial (e.g.
`ApprovalDeniedError` or `run_state="approval_denied"`) with partial
turn stats preserved.

Actual: validation error indistinguishable from model schema failure.

Impact: approval-gated agents must string-match runtime prose to
handle denial correctly; denial telemetry (stats) is lost.

Happy to submit a fix PR once the direction is confirmed.

---

## Issue 2 — StubProvider not selectable from config

**Title:** `[0.1.25] StubProvider is registered but rejected by config validation ("Unknown provider 'stub'")`

**Body:**

Environment: OpenMinion 0.1.25 (PyPI), Python 3.12.3, Linux. Found
while building RegimeDesk for Cortensor Hackathon #5.

Setting `"provider": "stub"` in `.openminion/agents.json` and running
any config-based `Agent` fails with:

```
PROVIDER_ERROR: Unknown provider 'stub'. Supported: anthropic, cerebras,
claude, cortensor, echo, groq, ollama, openai, openrouter
```

The `echo` provider is selectable but cannot emit tool calls, so there
is currently no config-selectable deterministic provider for offline
tests. Builders must stand up their own OpenAI-compatible endpoint
(and answer the runtime's internal freshness/judge calls) or spend
real model calls in CI.

Expected: `stub` (or a scripted-response provider) accepted in config
for testing, or documentation blessing the local-endpoint pattern with
a minimal example.

Actual: config validation rejects the registered stub provider.

Impact: offline/reproducible testing of tool-using agents requires
undocumented workarounds; hackathon builders on free tiers hit this
first.

Happy to submit a fix PR once the direction is confirmed.
