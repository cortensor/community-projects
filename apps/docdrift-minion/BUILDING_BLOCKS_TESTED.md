# Building Blocks Tested

Entry numbers refer to [FINDINGS.md](FINDINGS.md).

| Building block | How docdrift uses it | What I found |
|---|---|---|
| Agent execution (`Agent`, `agent.run`) | One `Agent` per run, one `run` per chunk | Works. One turn costs 5 to 16 model calls (entries 8, 22) |
| Tools (`@tool`, scopes) | Three `READ_ONLY` idempotent tools and one bare tool | Read-only tools run without asking. Passing `tools=` replaces the default tool set (entry 17) |
| Approval (`approval_callback`) | `write_patch` waits for `y/N` | Works on two real models. A denial ends the turn with a fixed reply (entries 12, 20) |
| Sessions (`session_id`) | One session per file | OpenMinion accepts the id. I did not test recall across chunks |
| Structured output (`output_type`) | Tried, then dropped | A denial fails validation and the exception drops the run's stats (entries 6, 7, 12; upstream #990, fix in openminion/openminion#1001) |
| Provider switching | `echo`, Groq, OpenRouter, Anthropic | `setup` and `config init` use different ids (entry 5). Groq's free plan cannot carry a tool loop (entries 17, 18) |
| Diagnostics (`doctor --check-turn`, `result.stats`) | Run summary in each report | `doctor` fails on an 8,000-token plan (entry 17) |
| Errors (`ProviderError`, `TurnTimeoutError`) | A failed chunk exits `2` | Both reach the caller (entries 13, 18, 19) |

Not tested: memory, skills, scheduled tasks, delegation, Cortensor Portal and
Router.
