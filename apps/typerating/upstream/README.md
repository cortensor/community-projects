# Upstream drafts

Not filed yet. Each one points at a replay that needs no model.

| File | Target | Evidence |
|---|---|---|
| `sessions_example.patch` | PR to `dev`: `examples/sdk/sessions.py` passes `resume=True` (added on `dev` for #941; the example still shows the failing shape) | `python -m typerating.replay runs/qwen3-14b "qwen3-14b|stock|M4s_same_agent|1"`: the turn-1 word is in 0 of 2 turn-2 requests |
| `ISSUE_unknown_tool_output_type.md` | new issue | `python -m typerating.replay runs/qwen3-14b "qwen3-14b|stock|M3_structured|1"` |
