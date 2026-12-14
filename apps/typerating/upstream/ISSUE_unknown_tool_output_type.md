# Draft issue for openminion/openminion

**Title:** output_type agent: a call to an unoffered tool name ends in the canned task-condition reply, reported as `AgentOutputValidationError: json_invalid`

**Version:** openminion 0.1.25 (PyPI), Python 3.12, model `mlx-community/Qwen3-14B-4bit` on `mlx_lm.server` 0.32.2

**Reproduce without a model** (the recorded model replies are played back in order):

```sh
git clone https://github.com/realcdh/typerating-openminion && cd typerating-openminion
uv venv -p 3.12 && . .venv/bin/activate && uv pip install -e .
python -m typerating.replay runs/qwen3-14b "qwen3-14b|stock|M3_structured|1"
```

The agent is `Agent(instructions="You review pull requests...", output_type=Review)` with no tools, asked to review a one-line PR description.

**What happens** (`runs/qwen3-14b/wire_stock.jsonl`, tag above):

1. The second request of the turn offers eight internal action tools (`tool_request`, `respond`, `coding`, `plan`, `research`, `decompose`, `clarify`, `review_diff`) plus the `task_update` and `freshness` sidecars.
2. The model sets `freshness.needs_live_data: true` and calls `github.fetch_pr`, a name that was never offered, with `task_update.set_conditions` quoting text that is not in the user message.
3. The runtime answers with `openminion: I could not safely update the task conditions...`.
4. `output_type` parses that sentence as JSON: `AgentOutputValidationError ... Invalid JSON ... input_value='openminion: I could not ...'`.

The same happens on variants 2 and 3. A no-SDK loop with the same model and prompt returned valid `Review` JSON 5 of 5 times.

**Expected:** the caller learns the turn ended in a task-condition rejection (a status on the result, or its own exception) instead of a JSON parse error; an unknown tool name gets a tool error the model can recover from.

**Related:** #927 (`question_quote`), #990 (validation error drops ids and stats), #1024 (`output_type` with tools). Removing `question_quote` from the schema did not fix this case: the shim arm also passed 2 of 5, ending in clarify loops instead.
