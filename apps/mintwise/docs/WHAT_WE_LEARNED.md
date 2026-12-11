# What we learned

Actionable notes for the OpenMinion and Cortensor teams, from building Mintwise on `openminion` 0.1.26 with a 3B local model on a CPU. Each item says what happened and what would help.

1. **Cancelling a turn may not cancel the model request.** After `TurnTimeoutError` I killed the client process, and the Ollama model server was still at about 590% CPU a minute later, working on the abandoned request, until I restarted the server. (The machine was also shared and busy at the time, so I cannot say how much of the slowdown was this.) Closing the HTTP request on cancel would settle it.
2. **There are two turn limits, and only one is a parameter.** `Agent.run(timeout_seconds=900)` was set, yet a follow-up turn stopped with `Stopped: turn time limit reached (300s/300s)`. I could not find a setting for that 300 s budget. A documented knob, or the message naming it, would help anyone running slow local models.
3. **The Ollama provider timeout default (60 s) is too short for a CPU model.** The failure arrives as `ProviderError: TIMEOUT` after the turn was already planned. A 600 s example in the Ollama setup docs, or a larger default for `ollama`, would save a first-run surprise. `openminion config` has no `set`, so the value has to be edited in `agents.json`.
4. **A freshness check can replace a good answer.** Three times the reply became "I couldn't provide a grounded current finance answer because Missing live-data evidence..." (or "...news answer..."): twice when the small model skipped the tool, and once for a plain no-tool prompt, "Give a headline and summary about the color blue", which asked for an exact date. The check is run by the same small model (`freshness_classify`), so on a weak model it adds a call and a coin flip. A way to switch it off for apps that only use their own tools, or a message that says "no tool was called", would be clearer.
5. **`forced_tools` is the difference between working and not for small models** and deserves a mention in the tool-use docs. It is only visible in the `Agent` signature.
6. **`AgentRunResult.text` starts with `openminion: ` on the console channel.** That is surprising next to `output_type=`, where the JSON recovery helps only when the model actually produced JSON. Apps have to strip the prefix. An option to get the bare reply would help.
7. **Tool argument names are not enforced against the schema before approval.** The approval callback received `{"mint_address": ...}` for a tool declared with `mint`. It is unclear whether the runtime maps, drops or rejects the argument. A clear error back to the model would make small models recover faster.
8. **Cost per turn is high for small models.** One tool call is about 7 model calls and 10,000 to 14,000 input tokens (entry, freshness classification, planning, reflection). A "lean" profile for local models would help.
9. **`Agent.run_stream` returns the result and reports progress through `on_delta`**; it is not an iterator. The docstring says so, but the name suggests otherwise.

## What worked well

- `@tool` with `min_scope="READ_ONLY"` is a clean way to separate reads from writes, and `approval_callback` is simple to wire up.
- Sessions made a correction turn cheap to write.
- `AgentOutputValidationError` carries `raw_text`, which made it easy to see what the model had said.
- Installing and running the whole thing from PyPI with a local model, and no key, took minutes.

## Suggested next step for builders

Do not trust a small model with facts. Let tools return the facts, keep them in a ledger, check the model's words against the ledger, and fall back to a plain template. That is what Mintwise does, and it is a good starter pattern for the OpenMinion examples.
