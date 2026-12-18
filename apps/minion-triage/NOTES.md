# Design notes

## Workflow shape

The triage run is deliberately split into three `Agent` runs that share one
`session_id`:

| Step | Agent config | Why separate |
| --- | --- | --- |
| Fetch | `tools=[fetch_open_issues]`, `forced_tools=[...]` | The tool call is verifiable on its own; the raw JSON can be inspected before any reasoning happens. |
| Classify | `output_type=TriageReport` | Structured output validation is the contract. Keeping tools out of this run makes validation failures unambiguous. |
| Save | `tools=[save_triage_report]`, `approval_callback` | The only side effect in the system, isolated behind the approval gate. |

Sharing the session id means the SDK's session store and diagnostics treat
the three runs as one workflow, which is how a maintainer would think about
it too.

## Model classifies, code renders

The Markdown report is rendered by `render.py`, never by the model. Model
output is data (a validated `TriageReport`); formatting is a deterministic
function of that data. This makes the output format stable across providers
and unit-testable with no provider at all (see `tests/test_render.py`).

## Provider strategy

The app is provider-neutral: everything provider-specific lives in
`agents.json`. Development used the Pollinations anonymous tier
(gpt-oss-20b) because it needs no key and no signup — but its
1-reply-per-45-seconds-per-IP limit is fundamentally at odds with multi-call
agent turns. `tools/pollinations_pacer.py` is the workaround: a local
serializing proxy that paces requests and retries on 402/429. With any
normally-provisioned provider (Cortensor Portal, GitHub Models, OpenAI, …)
the pacer is unnecessary; only `base_url` changes.

## Failure handling

- `ProviderError` is caught in the CLI and reported with its code; the
  process exits 1 without a partial report.
- `AgentOutputValidationError` propagates with the raw model text attached,
  which made debugging the classification prompt fast.
- If the save approval is denied, the workflow still returns the validated
  report to the caller and says so — a denied write is a policy outcome, not
  a crash.
