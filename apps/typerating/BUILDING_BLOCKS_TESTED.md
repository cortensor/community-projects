# Building Blocks Tested

Ride `qwen3-14b`: `openminion==0.1.25`, `mlx-community/Qwen3-14B-4bit` on `mlx_lm.server` 0.32.2 (thinking off, `--max-tokens 2048`), Apple M4 Pro 48 GB, no request sets a temperature so the server default 0.0 applies (greedy) on every arm, 5 prompt variants per manoeuvre. Raw files: `runs/qwen3-14b/`.

| Building block | SDK surface used | Manoeuvre | Stock SDK | SDK + shim | Raw loop (no SDK) | Verdict for this model |
|---|---|---|---|---|---|---|
| Agent execution, tools | `Agent(tools=)`, `@tool(min_scope="READ_ONLY", idempotent=True)` | M1 single tool call | 5/5 | 5/5 | 5/5 | works; 7 model requests per question |
| Tools, multi-step loop | two tools, chained arguments | M2 tool chain | 5/5 | 5/5 | 5/5 | works; 7.8 requests per question |
| Structured output | `Agent(output_type=Review)` (pydantic), `result.output` | M3 | 2/5 | 2/5 | 5/5 | fails 3 of 5 on the SDK path; error reads as invalid JSON |
| Sessions | same `session_id`, two `Agent` instances | M4 | 0/5 | 0/5 | 5/5 | each `run` starts a new thread (#941) |
| Sessions (control) | same `session_id`, one `Agent`, two `run` calls | M4s | 0/5 | 0/5 | 5/5 | same; the shape of `examples/sdk/sessions.py` |
| Sessions (workaround) | `agent.run(..., thread_id=first.thread_id)` | M4t | 2/5 | 4/5 | 5/5 | history arrives; remaining failures are unoffered `memory.*` calls and unparseable tool JSON |
| Delegation | `subagent(parent, name=, instructions=, timeout_seconds=)` | M5 | 5/5 | 5/5 | 5/5 (single chat, no delegation) | works |
| Permissions, approvals | `@tool` without a read-only scope, `approval_callback` returning `False` | M6 | 5/5 | 5/5 | no equivalent | callback asked every time, tool never ran |
| Provider wiring | `openminion setup --provider custom-openai-compatible` | all | ok | ok | — | one isolated `OPENMINION_HOME` per arm |
| Record and replay | local stub serves the recorded replies to `Agent` in order (`typerating.replay`) | all SDK trials | 40/40 same outcome | 40/40 same outcome | — | every card failure reproduces with no model |
| Agent as a product feature | examiner `Agent`: three read-only tools, one approval-gated `record_verdict`, session per model label | `examiner.py` | see `runs/qwen3-14b/VERDICT.md` | — | — | final text cut once, token budget hit once (WHAT_WE_LEARNED § 5) |

The shim arm is the same SDK behind a proxy that deletes `question_quote` from the injected `task_update` schema (#927). It is a measurement, not a patch we ship.

Not tested: memory store, skills, scheduled tasks, handoff with approval, Cortensor Portal and Router (no access key). The card names them under the table as "Not rated in this ride" so a missing row is never read as a pass.
