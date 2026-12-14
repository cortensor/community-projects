# OpenMinion Building Blocks Tested

Tested version: `openminion==0.1.25` with Python 3.12/3.13, Ubuntu/WSL2 and Colab Tesla T4, Ollama `qwen2.5:3b or qwen2.5:7b`.

## Results

| Building block | Result | Evidence / notes |
| --- | --- | --- |
| `APIRuntime.from_config_path` | Works | One application-owned runtime is shared by the evidence, memory, action, and formatter agents in `src/opportunity_shepherd/app.py`. Startup is noisy but stable. |
| `Agent` SDK | Works | Four narrowly scoped agents are used instead of one prompt doing everything. Context-manager shutdown completed cleanly in demo runs. |
| Durable `session_id` + explicit `thread_id` | Works with required bookkeeping | A no-tool continuity agent remembered baseline facts across separate Python processes. The application must persist the returned `thread_id`; using the same `session_id` alone is not enough. |
| `@tool(min_scope="READ_ONLY", idempotent=True)` | Works | `load_opportunity_feed` and `diff_against_snapshot` execute through OpenMinion tool selection/forced-tool lanes. |
| Write tool + `approval_callback` | Works | `queue_human_action` appends one JSONL record only after callback approval. `--auto-approve` is used only for unattended demo recording. |
| `forced_tools` | Works best in fresh worker sessions | Read tools are forced for evidence collection; the write tool is forced only in the separate action stage after the memory analysis exists. In one alpha run, reusing a settled evidence session produced a `terminal_parent` respond-mode turn with no tool execution; fresh per-scan worker session ids avoid that contamination. |
| Typed `output_type` with Pydantic | Works after tolerant application schema design | `ShepherdReport` validates exact snake_case JSON and camelCase aliases such as `humanApprovalRequired`, because small qwen models sometimes rewrite key casing despite explicit instructions. The deterministic arrays are still reattached by application code after validation. The alpha freshness guard can still rewrite a local formatting answer into a live-data refusal; exact local-task wording reduced that failure and a deterministic fallback prevents state corruption. |
| Closure judge / act lane | Partially broken upstream | A qwen tool turn intermittently failed after tool execution with `brain.closure_gate.failed` / `judge memory use references unavailable memory`, matching `openminion/openminion#1119`. Another forced write turn timed out after the approval callback and JSONL write had already completed. The app therefore treats deterministic tool output and local side-effect verification as authoritative instead of relying on the model-written final tool-turn narrative. |
| Hidden `task_update` entry contract | Fragile with small local models | Some forced-tool turns returned `I could not safely update the task conditions...` as ordinary text and executed no tool. This matches upstream issues `openminion/openminion#719`, `#870`, and `#895`. Explicitly instructing the model to emit `operation=start`, `expected_revision=0`, a concise objective, and a verbatim `user_quote` turned a failing local probe into a successful approval-gated write, but this remains an upstream reliability issue rather than an application-level fix. |

## Important implementation choice

The project deliberately separates evidence authority:

1. OpenMinion read-only tools load and diff the feed.
2. Application code independently computes the same deterministic diff before saving state.
3. The memory agent interprets canonical evidence in a no-tool continuity thread.
4. A separate forced write-tool turn queues the operator-approved action.
5. A formatter agent produces the typed report, with a deterministic fallback if the alpha freshness guard rewrites the formatting answer.
6. Evidence/action/formatter workers receive fresh per-scan session ids; only the no-tool continuity analyst deliberately resumes prior memory.

This is not a workaround that hides tool use; the tools really execute. It prevents a known alpha closure-judge failure from invalidating the whole workflow after side effects have already occurred.

## Validation performed

```bash
PYTHONPATH=src pytest -q
# 4 passed
```

The committed demo artifacts came from two separate Python processes on a Colab Tesla T4 runtime using the same logical session id and the persisted thread id. The second artifact shows `thread_continued: true`, one new item, one changed item, `formatter_fallback: false`, and one newly approved JSONL action receipt. Raw run logs are not committed because OpenMinion/Ollama logging is very verbose; the concise JSON artifacts and queue receipts are committed instead.
