# Building Blocks Tested

Tested with OpenMinion 0.1.22 during Cortensor Hackathon #5.

| Block | Result | Evidence |
|---|---|---|
| Agent execution | Worked | Real model runs reached tool execution on 28-30 Nov 2026. |
| Tools (`@tool`) | Worked | `read_file` was called and its result used by the model. |
| Permissions / approval | Worked after API correction | `run_poc` executed only through the approval callback. In 0.1.22 the callback belongs on `agent.run(...)`, with signature `(tool_name, args, approval_id)`, not on the `Agent(...)` constructor. |
| Sessions | Worked | Named session IDs were used across validation runs. |
| Typed output (`output_type=`) | Rough edge | Repeated failures included token-budget errors and unparseable final verdicts on free models. The app therefore requests JSON in free text and validates it with Pydantic, with a deterministic marker fallback. |
| Memory | Not proven | Five probes did not demonstrate reliable session recall with the free model used: answers deflected or quoted workspace files instead of recalling the earlier fact. This is reported as a finding, not claimed as a feature. |
| Provider errors | Worked | Provider and timeout failures surface as typed exceptions that the CLI can report cleanly. |
| Model routing | Rough edge | `model="openrouter:<id>"` produced HTTP 400 because the provider prefix was sent as part of the model ID; using the configured default model worked. |

## Reproducible findings

### Approval callback placement

Expected from the prototype's first reading of the API: pass
`approval_callback` to `Agent(...)`. Actual on 0.1.22: construction/runtime
failed before model execution. Moving it to `agent.run(...)` and using
`(tool_name, args, approval_id)` fixed both prototypes.

### Final verdict formatting

Expected: the model returns the requested JSON verdict after tools run.
Actual in the 30 Nov e2e run: the demo server started, approval was granted,
the PoC executed, but the final text contained no JSON object. The current
app keeps the observed evidence and falls back to the report's declared
marker instead of discarding a completed validation.

### Session memory recall

Expected: a later turn recalls a code word from the same session. Actual
across five probes: refusal/deflection or quoting the probe file. No memory
claim is made in this submission.

### Tool scope for approval-gated execution (18 Dec 2026)

`min_scope="WRITE"` crashed with `RUNTIME_ERROR: 'WRITE'`; `POWER_USER`
requested approval but the tool never executed (empty PoC output).
`WRITE_SAFE` requested approval and executed after operator approval:
real GLM-5.3-Flash run, XSS case CONFIRMED with `REFLECTED` output.
