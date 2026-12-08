# Building blocks tested

This file repeats one section of [README.md](README.md) for the hackathon submission layout.

| Block | Used here | Result on 0.1.25 with the `gemini` preset |
|---|---|---|
| `openminion setup --provider ... --no-chat` | yes | Works. Writes `./.openminion/agents.json`; docs/getting-started.md says setup writes `~/.openminion/agents.json` (`repro/setup_config_path.py`). I found no upstream report and filed it as [openminion#976](https://github.com/openminion/openminion/issues/976); the draft is `samples/report4.md`. |
| `openminion doctor --check-turn` | yes | Works. When the provider returns 503 it sends 9 requests in under four seconds (`repro/provider_503.py`, no real provider needed). The waits were 0.3 s and 0.6 s, three times over; inside one retry loop the installed source doubles the wait (`modules/llm/runtime/flow.py`), and the loop itself is repeated. This retry behaviour is already reported in #717 and #759, not a new bug. With 429 and `Retry-After` it sends 1 request, which matches the #717 fix released in 0.1.24. |
| `Agent.run` with `@tool` and `forced_tools` | yes | Works. This is what the tool is built on. On `gemini-3.5-flash-lite`, a forced first call with one argument was accepted first time in 17 of 17 runs (15 of them with a fixed first line in the user message, 2 before that design); with ten arguments or none it was mostly rejected (`FINDINGS.md`). On `gemini-3.1-flash-lite` and `gemini-3-flash-preview`, all 25 saved runs of the one-turn design finished in the first attempt of the main turn (21 and 4 runs: 19 on 2026-12-03, four in `demo/transcript_2.txt`, two in `demo/transcript_gemini3_partial.txt`). The rules around the turn changed between those runs. Runs that ended without a verdict were not saved and are not in that count: on 2026-12-03 one turn timeout and four rate-limited runs, on 2026-12-04 one turn timeout and one HTTP 503, on 2026-12-08 one rate-limited run. |
| Several tool calls in one turn | yes | Works. `task_update` is handled in the model's first response of a turn (`modules/brain/loop/context/task_entry.py` in the installed package); the tool call in a later response of the same turn did not carry it in my runs. |
| `Agent.run`, plain turn | tested | First turn replaced by a canned clarify reply on `gemini-3.5-flash-lite` and `gemini-2.5-flash` (upstream #719). |
| `output_type` structured output | tested | Same canned reply; in one run the JSON arrived behind the `openminion: ` prefix with backslash-escaped quotes and failed validation (the prefix is upstream #567). |
| Same `session_id` across two `Agent` objects | tested | The second agent did not recall the first turn in the one run I made. Not investigated. |
| Approvals, delegation, memory, streaming | no | Not tested. |
| Cortensor Portal / Router presets | no | Not tested. I had no Cortensor key. |

Scripts that reproduce the tested rows are in `repro/`. The raw log with times is `FINDINGS.md`.
