# What we learned

Product feedback for OpenMinion 0.1.25 from building docsrun. Each point links to a finding with steps, expected and actual results, and a repro or request id ([FINDINGS.md](FINDINGS.md)). Three of them are already open upstream (#811, #777, #853); we confirm them on 0.1.25 and add what they did to a real agent.

## Fix first

1. **Keep tool names consistent in the history** (finding 7). The model is offered `tool_request`; the history replays `tool.request`, which OpenAI-compatible APIs reject. A plain "remember X" turn fails; the SDK's own `examples/sdk/sessions.py` did in one of our runs. Map runtime names back to the offered names when building the history.
2. **Send `output_type` to the model** (finding 4, open as #853). The schema is only used to validate after the turn. Pass `model_json_schema()` as `response_format` where the provider supports it, or put it in the final-answer pass. The SDK's `examples/sdk/error_handling.py` and `structured_output.py` both ended in their invalid-output branch in our review.
3. **One config location** (finding 1). `setup` and `config init` write `./.openminion/agents.json`; the bare launch reads `~/.openminion/agents.json`, so in a terminal it asks for setup again. Write where the launcher reads, or read both, and print the path written.

## Make the SDK honest about limits

4. **Warn when instructions are cut** (finding 2, open as #811). About 640 characters of `Agent(instructions=...)` reach the model; the rest is cut inside the prompt with no warning to the caller. Our first investigator answered about examples it had never seen; a warning, or a larger identity budget for SDK instructions, would have pointed straight at the cause.
5. **A lean mode for SDK agents** (finding 3, measured in #777). Each `run()` wraps the tool calls in an entry call, a freshness classifier, continue checks and a closure judge: 7 to 8 calls for a one-tool turn. On a slow provider that multiplies latency; on Portal it was the difference between an answer and a timeout (finding 5).
6. **Say what is wrong** (finding 6). `openminion --dir` without a terminal prints 137 lines of usage and exits 1; `--add-dir` already prints the right one-line error.

## Docs

7. **Docs examples should run.** docsrun runs every example in the 0.1.25 docs as written. Most failures are fine (a placeholder to fill in, a terminal, a credential), and the site says which. The ones that are not, such as `--agent default` in `examples/providers/README.md` when setup creates the profile `openminion`, are listed with the agent's proposed fix and what happened when docsrun ran it (on 0.1.25 no proposed fix passed). Running docsrun in CI on each release would catch them before readers do.

## What worked well

- `@tool` with `min_scope="READ_ONLY"` and `approval_callback`: a clean split between tools that run freely and tools that must ask. Every approval docsrun gave is recorded.
- `forced_tools`: a reliable way to hand the agent its case as the first tool result, which also worked around finding 2.
- `run_id`, stats and provider request ids on every result made each claim on the site traceable.
- The Cortensor Portal preset (`setup --provider cortensor-portal`) configured cleanly; the Portal's model latency, not the preset, was the problem on 2026-12-03.
