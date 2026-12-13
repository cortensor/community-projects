# Builder quick reference — symptom, command, versions, workaround

If you are building on OpenMinion 0.1 and something below happened to you, this is the shortest
path from the symptom to what we found. Every row points at the probe or the evidence file that
measured it; every workaround is one this project runs in production.

| Symptom | What is happening | Versions | Workaround we use | Reproduce / evidence |
|---|---|---|---|---|
| The first `Agent.run()` on a profile whose `name` differs from its key raises `UnknownProfileError` naming a profile that does not exist | The run resolves the profile by its declared name, not the `agents` key | 0.1.24 | keep `name` identical to the key, or pass the object not the name | [issue #922](https://github.com/openminion/openminion/issues/922) |
| A turn with no `default_channel` is refused ("channel is required") | The profile has no fallback channel | 0.1.22, 0.1.24 | set `default_channel: console` in the agent config | probe **P02** (`evidence/probes/versions/*/probes.md`) |
| After one failed turn, every later turn in that session fails the same way | The failed turn binds the session to `channel=''` for good | 0.1.22, 0.1.24 | start a fresh session after a failure (`--fresh-session`) | probe **P03** |
| `Agent(...)` accepts your tools, then `Agent.run()` crashes with a duplicate-name error | A duplicated `@tool` is de-duplicated from `self.tools` but still registered as a tool family | 0.1.24 | dedupe the list before passing it (`dict` by name) | probe **P04**, [issue #918](https://github.com/openminion/openminion/issues/918) |
| The final text fails `AgentOutputValidationError` though the model looked right | `output_type` is validated but its schema is never sent to the model | 0.1.22–0.1.26 | validate at the tool boundary: one `submit_*` tool with typed Pydantic args, and do not rely on `output_type` | probe **P09**, [issue #853](https://github.com/openminion/openminion/issues/853) |
| The console channel prefixes the final text with `default: ` and JSON parsing fails | The channel prepends the agent id | 0.1.22–0.1.26 | strip a leading `^[\\w-]+:\\s*` before parsing | `evidence/requests/req-00*.resp.json` |
| A tool call is thrown away and the answer is "I could not safely update the task conditions" | An optional `task_update` the model volunteered failed validation and replaced the whole turn | 0.1.22–0.1.25 | put the objective and the exact quote in the system prompt and ask for **no** `task_update`; retry once with a narrower prompt | probe **P10**, [issue #719](https://github.com/openminion/openminion/issues/719) |
| `forced_tools=["x"]` finishes with zero tool calls and no warning | `forced_tools` narrows the *entry* request; it is not enforced by the provider | 0.1.20+ (Ollama), measured on 0.1.22–0.1.25 | instruct in the prompt and assert on the result; do not trust `forced_tools` alone | probe **P08**, [issue #724](https://github.com/openminion/openminion/issues/724) |
| A provider refuses every turn with HTTP 401 because it needs its own header | No adapter reads a custom header from the provider config | 0.1.22–0.1.26 | put the header in a local proxy in front of the provider (this project does exactly that) | [issue #912](https://github.com/openminion/openminion/issues/912) |
| HTTP 413 "Prompt too long … 16,000 characters max" on a free tier | The request counts messages **and** tool schemas; each tool adds ~1.5k characters | free tiers | one issue per turn, a small toolset, and a local rate-limit proxy | `docs/WHAT_WE_LEARNED.md` §7 |
| A trivial one-tool turn takes minutes | One turn costs six model calls (entry, act, freshness, closure, reflect, fact extraction) | 0.1.22 | batch work off the interactive path; on a 45 s-per-call tier one issue per turn | `docs/WHAT_WE_LEARNED.md` §8 |

## The five commands this project actually uses

```bash
# 1. does the SDK behave as documented? (10 probes, no model, ~10 s)
PYTHONPATH=src:probes python3 probes/run_probes.py

# 2. does the product work without a model or a key? (whole pipeline, ~10 s)
PYTHONPATH=src:probes python3 scripts/demo_offline.py

# 3. a real model-backed run through the local proxy (free tier, 1 issue, ~4 min)
sh scripts/demo.sh --limit 1

# 4. the same pipeline against your own provider
CORTENSOR_API_KEY=... issue-radar --config config/agents.cortensor.example.json triage --repo openminion/openminion --limit 8

# 5. was the decision right? (reference vs run, per field)
PYTHONPATH=src python3 tools/evaluate_recorded_run.py var/audit-decisions.json
```

## What is untested here

- **Cortensor Portal and Gemma4:** no access was available to this builder; the preset is
  supplied and labelled untested.
- **A provider without a character cap:** the batched configuration (`--limit 8 --batch-size 5`)
  is the intended one and has not been run here.
- **Windows:** every measurement in this repository was taken on Linux x86_64.
