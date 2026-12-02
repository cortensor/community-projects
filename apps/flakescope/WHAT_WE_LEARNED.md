# What We Learned

Feedback from building and running FlakeScope on `openminion==0.1.24` and on `dev` (01c20e5c), with DeepSeek (`deepseek-flash`) behind the OpenAI-compatible provider.

## 1. One run says little; repeat runs find the bugs

Every finding below came from running the same three-line README agent 8 or more times. Most single runs looked fine.

| Symptom | Rate (this model) | Visible to the user? | Report |
|---|---|---|---|
| Closure judge output rejected because an advisory critique field was over its 120-char cap | 4 of 16 runs | 0.1.24: no, closure fails open. `dev`: yes, turn stops with "closure judgment unavailable" | [openminion#925](https://github.com/openminion/openminion/issues/925) |
| `context.manifest.validation_failed` logged on every closure judgment | 25 of 25 runs | no, but it duplicates the whole manifest in telemetry | [openminion#926](https://github.com/openminion/openminion/issues/926) |
| `question_quote` filled on a first turn, task update rejected, canned "restate the task" reply | 2 of 8 runs on `dev`; 2 of ~25 earlier runs | yes | [openminion#927](https://github.com/openminion/openminion/issues/927) |
| `<confident_complete>` / `<session_work_summary>` markup left in the user's answer | 1 of 3 reviewer-probe runs; deterministic when two valid trailers arrive in reverse order | yes | [openminion#928](https://github.com/openminion/openminion/issues/928) |
| Order lookup classified as a dated "shopping" freshness question; answer replaced by a refusal | 2 of 8 runs on 0.1.24 | yes | not filed yet |

Suggestion: ship a repeat-run harness, or at least document the telemetry signals that mark a degraded turn. Today the user-facing text is the only obvious signal, and on 0.1.24 the closure failures don't show in it.

## 2. The same probe verifies a fix

Each fix branch on the same `dev` base was probed 8 times with `--no-agent`. Each fix removed exactly its own symptom:

| Build | `question_quote` rejected (user-visible) | Closure call untracked |
|---|---|---|
| `dev` + #926 fix | 2/8 | 0/8 |
| `dev` + #927 fix | 0/8 | 8/8 |

A before/after probe like this is cheap evidence to attach to a fix PR.

## 3. Provider contract conformance is the real risk with OpenAI-compatible models

The runtime sends JSON schemas with `maxLength` caps and then validates strictly. DeepSeek does not enforce `maxLength`, so roughly a quarter of closure judgments broke a cap. In one call it also returned the forced `submit_output` call as JSON text in `content` (`finish_reason: stop`); the hybrid tool-call strategy recovered it.

Suggestion: keep the verdict strict, but don't let optional advisory fields void it (#925). Per-provider conformance counts in `openminion doctor` would also help.

## 4. Telemetry is good for diagnosis once you know where to look

`OPENMINION_DATA_ROOT/telemetry/telemetry.db` omits content but keeps event types, statuses and reason codes. That was enough to find #926 and to confirm the 0.1.24 closure failures. Notes:

- `brain.fail_closed.judge_invalid_output` keeps only `reason: RuntimeError`, and `brain.closure_gate.invalid_structured_output` drops its `error` field. Finding the field-level cause took a raw HTTP capture. A bounded, content-free field path such as `post_completion_critique.next_time_action:string_too_long` would make this one query.
- Separate runs need separate `OPENMINION_DATA_ROOT`s. Otherwise sessions and telemetry from different runs mix in one DB.

## 5. SDK surface notes

- `Agent(output_type=Model)` validates the reply but does not give the model the schema. FlakeScope writes the JSON shape into `instructions`. Passing `model_json_schema()` to the provider, or at least documenting this, would save builders a failed run.
- The `@tool` docstring explains the action-policy classification clearly. `run_probe` uses the default (`WRITE_SAFE`, not idempotent), so it reaches `approval_callback`; the read-only tools never do. That gives a clean way to put a token budget behind a human or policy gate.
- `ProviderError` and `AgentOutputValidationError` are importable from the top-level package and are enough for a CLI fallback path.
- Local development: the full `tests/brain` suite on Windows needs `PYTHONUTF8=1`, or fixture reads fail with GBK decode errors. About 110 tests fail on a clean `dev` checkout on Windows (path and newline handling), which makes "no new failures" the practical bar for contributors there.
