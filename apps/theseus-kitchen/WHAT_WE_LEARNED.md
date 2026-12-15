# What We Learned: THESEUS

1. **Compare with a control.** In two of three memory runs the new version looked better than the old one. It was chance: the model happened not to write the note that hides the fact. Without a control arm and the recorded requests, that would have been published as an improvement.
2. **Look at the request, not at the answer.** Most surprises were visible only in what the runtime sent to the model. A supported way to see the final request would help every OpenMinion builder.
3. **Silence is the common thread.** Cut instructions, cut memory, an ignored temperature and a dropped tool call all end in a normal-looking result. One field in `AgentRunResult` that lists what was shortened or refused would have saved most of the search.
4. **A copied home is not independent.** `storage.path` is absolute, so a rehearsal on a copy can write into the original.
5. **Use both kinds of runs.** Scripted runs isolate the runtime, but only the live ones found the memory bug.

## Suggestions, most useful first

- **T-05:** leave `post_completion_critique` out of the memory block for the agent, as `session_summary` already is. With that change the remembered allergy is sent again.
- **T-04:** pass `generation_defaults` on in `_runtime_llmctl_config`. With that change the temperature arrives at the model.
- **T-06:** let `config init` store a path relative to the home. Until then, warn when `storage.path` lies outside it.
- **T-07:** let `storage verify` check the databases of the home it is given.
- **T-02:** 0.1.26 adds `Agent.run(..., resume=True)`, which solves it. `examples/sdk/sessions.py` in that release still relies on `session_id` alone and should use it.
