# What We Learned

Actionable product feedback for OpenMinion, from building Oryn and from a 54-run provider matrix ([matrix](https://github.com/SannyDermawan/Oryn/blob/main/docs/PROVIDER-MATRIX.md)).

1. **Cancellation should not rewrite history.** If a handler returned, the transcript should say so. This matters most for the agents that need approval gates: the ones that send, pay or delete.
2. **A CLI that writes should have a reader.** Memory blocks can be pinned and listed while no turn can ever use them; either wire the flag or warn on `pin`.
3. **`task_update` should be opt-in per tool.** In our runs it was the difference between a tool running and "please restate the task".
4. **Pick the model per workflow.** On the same five cases `qwen3.8-27b` was far steadier than the two `gpt-oss` models, mostly on knowing when to ask.
5. **Add `max_tool_calls`, an ephemeral session and a typed answer to a clarification.** Single-decision agents need all three and currently build them around the SDK.
6. **Approval gates fit "AI proposes, code executes" well.** Holding the action, showing it to a person and executing it elsewhere needed no workaround.
