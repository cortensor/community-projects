# What we learned

openminion 0.1.27. The notes below are things a caller can act on. Repros are in `BUILDING_BLOCKS_TESTED.md` and `tests/test_sdk.py`.

1. Do not use the echo provider to test tools, approvals, or structured output. `forced_tools` still yields `tool_calls_count` `"0"`, and `output_type` raises `AgentOutputValidationError` because the body is `openminion: <your message>`. Echo is useful as a session-id stamp and as `doctor --check-turn`. It is not useful as a stand-in for a tool-calling model. A one-line note in the echo provider docstring, next to the existing behaviour, would have saved a wrong test.

2. `config init --provider echo` names the profile `openminion`. Passing `agent_id="echo"` fails with `Unknown agent profile 'echo'`. The provider id and the profile id are different, and the error is the first thing a sample will hit. `config init` could set the profile name to the provider id, or the error could say "the profile is 'openminion', the provider is 'echo'".

3. A second profile requires top-level `default_agent` before any turn. Without it, `APIRuntime` raises `multi-agent config requires explicit 'default_agent'` while plugins load, which looks like a crash rather than a config hint. After `default_agent` is set, reusing a session across profiles fails with `Session '…' belongs to agent 'openminion', not 'groq'`. That second error is clear. The first one should mention `default_agent` in the config-init help, because adding a profile by hand is how you discover it.

4. `tool_calls_count` in `result.metadata` is the string `"0"`, not the integer 0. Callers that compare with `== 0` will mis-read a successful empty turn. Return an int, or document the string.

5. `Handoff(name="reviewer")` does not create `transfer_to_reviewer`. The `transfer_to_` prefix is added only when `name` is omitted, from `Agent.name`. The class docstring says the tool is `transfer_to_<name>`. Those two should match, or the docstring should say that an explicit `name` is the full tool name.

6. `subagent(..., memory_posture=...)` raises `developer subagent memory grants are not bound in v1` for anything but `"none"`. The parameter reads as if it works. Rejecting it in the signature (or a docstring example that says "only none in v1") would stop callers writing grants that cannot bind.

7. The approval callback may be a blocking function. The brain path does `bool(result)` when the callback is not awaitable, on the worker thread. That matches a browser gate that waits on `threading.Event`. An async callback is also bridged, which the older examples do not mention. A short comment on `Agent.run` that both forms work, and that a blocking callback must not need the event-loop thread, would match the code.

8. `setup --list-providers` shows `cortensor-portal` and `cortensor-router`. The runtime's supported set and `config init --provider` only know `cortensor`, and the generated block points at `http://127.0.0.1:8080/api/v2/completions`, while the portal preset's base URL is `https://api.cortensor.app/v1`. Picking "Cortensor" in the two CLIs does not select the same host. One id, one base URL, in both places.

9. A fresh groq profile still pins `llama-3.3-70b-versatile`. We did not repeat the earlier 404 (no key). If that model is gone, the default in `config init` is a guaranteed first-call failure. Pin a model the preset list still returns.

10. Keep the business record out of agent memory. DryUndo stores receipts in its own SQLite file and writes the OpenMinion `session_id`, `run_id`, and `thread_id` beside them. Echo proved why: the model text is not the checksum. The SDK is a good place to keep saying that next to `session_id`, because sessions feel like a database and they are not one.
