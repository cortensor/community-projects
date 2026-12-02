# Building Blocks Tested

`openminion==0.1.24` from PyPI; bug reproductions also on `dev` 01c20e5c. Python 3.12, Windows 11. Model: DeepSeek `deepseek-flash` through the `openai` provider (`tool_call_strategy: hybrid`).

| Building block | Where FlakeScope uses it | Worked | Did not work / rough edge |
|---|---|---|---|
| `Agent` facade (`instructions`, `tools`, `session_id`, `config_path`, context manager) | `flakescope/agent.py`, `examples/order_agent.py` | Ran the README agent and the reviewer agent unchanged. | The README example itself fails intermittently with this model; see #925 and #927. |
| `@tool(min_scope="READ_ONLY", idempotent=True)` | `inspect_symptom`, `known_issue` | Ran without confirmation, as the decorator documents. | — |
| `@tool` default (`WRITE_SAFE`, not idempotent) | `run_probe`, which spends tokens | Every call reached `approval_callback` before running. | — |
| `approval_callback` on `Agent.run` | CLI budget gate (`--max-runs`, `--yes`) | Got the tool name, arguments and an approval id; returning `False` blocks the tool. | — |
| `output_type=ProbeReport` (pydantic v2) | Reviewer verdict and findings | The reply is validated and `result.output` is typed. | The schema is not sent to the model, so the JSON shape has to be written into `instructions`. |
| `ProviderError`, `AgentOutputValidationError` | CLI fallback to the deterministic report | Both are importable from `openminion` and carry useful messages. | — |
| Telemetry DB (`$OPENMINION_DATA_ROOT/telemetry/telemetry.db`) | `probe.telemetry_events`, read-only | Event types, status and reason codes, with content omitted. Enough to detect closure failures and task-context rejections. | The field-level cause of a closure-judge rejection is not recorded; see What We Learned §4. |
| Per-run data roots (`OPENMINION_HOME`, `OPENMINION_DATA_ROOT`) | One isolated root per probed run | Each run gets its own sessions and telemetry. | — |
| Task-context sidecar (`task_update`) | Exercised by every probed run | Validated strictly. | A filled `question_quote` with no pending clarification always fails the turn (#927). |
| Closure judge / fail-closed finalization | Exercised by every probed run | `dev` fails closed when no verdict is produced (#906). | An over-length advisory critique voids a valid verdict (#925). The judge's LLM call is not in the call-order tracker (#926). |
| Typed signal trailers (`confident_complete`, `session_work_summary`, ...) | Exercised by every probed run | A single trailer at the end of the reply is parsed and stripped. | A trailer that is not last, or whose payload does not validate, stays in the user-visible reply (#928). |
| Freshness verification | Exercised by every probed run | — | A local order lookup was sometimes classified as a dated shopping question and the answer was replaced by a refusal. Not filed yet. |
| Internal schemas `ClosureJudgment`, `TaskContextUpdate` | `flakescope/capture.py` conformance checks | Running the runtime's own validators gives exact field paths. | They are internal imports, not public SDK; a version bump may move them. |

## Bugs found and reported

- [openminion#925](https://github.com/openminion/openminion/issues/925): an over-length `post_completion_critique` voids a valid closure verdict and stops the turn. Fix branch ready.
- [openminion#926](https://github.com/openminion/openminion/issues/926): closure judge calls are not registered with the call-order tracker, so every closure emits `context.manifest.validation_failed`. Fix branch ready.
- [openminion#927](https://github.com/openminion/openminion/issues/927): the entry schema offers `question_quote` with no pending clarification, so a filled field always fails the task update. Fix branch ready.
- [openminion#928](https://github.com/openminion/openminion/issues/928): a signal trailer that is not last in the reply is neither parsed nor stripped and reaches the user. Deterministic reproduction included; a fix will follow once the approach is confirmed.

Each fix for #925–#927 keeps validation strict and adds a regression test that fails without the fix. On Windows, the brain and context suites show no new failures against a clean `dev` checkout. PRs will be opened once maintainers confirm the fixes are in scope.
