# Building blocks tested

OpenMinion `0.1.26` on Python 3.12, macOS. "Worked" means used in Rehearsal and covered by its tests
(`pytest`: 51 tests, 7 of them through the real OpenMinion runtime) and by eight live rehearsals on
Cerebras `gpt-oss-120b` (64 turns, 224 model calls; three of OpenMinion's `plan-checkpoints` skill,
three of our revised copy and two of a short skill written to fit). Findings marked **new** were not in
OpenMinion's issue tracker when we searched it (355 issues, 13 Dec 2026); details and reproduction
steps are in [docs/FINDINGS.md](docs/FINDINGS.md).

| building block | how Rehearsal uses it | result |
|---|---|---|
| `Agent` + `Agent.run()` | the agent under test, one turn per practice request | worked, including 64 live turns |
| `agent_id` profiles + `skill_catalog` | three profiles in one config; judge and writer see no skills | worked; an unknown id gives an empty catalog and skips selection (verified: 0 picker calls for the judge) |
| typed `output_type` (Pydantic) | `JudgeReport` from the judge, `DraftCases` from the case writer | worked, but live it raised `AgentOutputValidationError` in 2 of 9 gradings (and in 1 of 4 in each run of the compact skill) although the model's JSON was valid: OpenMinion's argument decoder turned the closure judge's JSON `final_answer` into a dict, so the turn ended in "closure judgment unavailable" (known: #1087; our evidence is on #1170); Rehearsal reads the verdicts from the model's reply |
| `approval_callback` | allow file tools in a sandbox, deny the rest, log every request | worked |
| `ProviderError`, `TurnTimeoutError`, `AgentOutputValidationError` | per-case failure handling, one judge retry | worked |
| `AgentRunResult.metadata` / `.stats` | call counts by purpose, token usage | worked, but values are JSON strings (`llm_call_counts_by_purpose`) — minor |
| `AgentRunResult.text` | what the user sees; compared with the model's own `respond` answer | prefixed with the agent's name — known (#1022); a canned reply instead of the model's answer in 12 of 48 live turns while `run_state` said completed — known (#719, #895), measured live (F6); the model's raw tool-call JSON in 3 of 48 — **new** (F7, not filed yet) |
| `respond` tool (answer turn) | where the model's answer is read from | `gpt-oss-120b` answered through it natively (30 turns) or as text in OpenMinion's unified-entry form `{"tool_calls": […]}` (15), and OpenMinion read both; 3 text replies held only the tool's arguments (`{"answer": …}`), and OpenMinion showed that JSON to the user (F7) |
| task context (`task_update`) | observed, not used | a `start` without `objective` gets the whole answer replaced; the schema marks `objective` optional while its description requires it (F6) |
| provider request timeout (`timeout_seconds`) | raised to 300 s in the throwaway home | the 60 s default is shorter than a free tier's back-off, so OpenMinion re-sends a request the recorder is still retrying |
| `instructions=` | short judge/writer instructions | long instructions are silently truncated — known (#811), designed around |
| `openminion setup --provider custom-openai-compatible` | writes the throwaway config, pointed at the recorder | worked; needs `OPENAI_COMPATIBLE_API_KEY` set even for a local endpoint |
| skill `test` | structural + portable-format check | reports **passed** while `portable_conformance.ok` is false — **new**, filed as #1185; by design unless `--require-portable` is given, the maintainers replied, and they are treating the output as unclear |
| skill `ingest` | stages SKILL.md | drops `when_to_use`, `scopes_required`, `outputs` from OpenMinion's own example as unknown keys — **new**, filed as #1186 |
| skill `admit` | switches the skill on with verification evidence and compare-and-swap | worked, including replacing an active version; live, it switched on the passing `release-notes-compact` (status `verified`) once we fixed a path bug on our side (OpenMinion refuses skill paths containing `..`) |
| skill `show` | reads the per-mode snippets OpenMinion stored | worked; shows the whole recipe *is* stored |
| LLM skill selection | the thing being rehearsed | live: 62 of 64 decisions right, no false picks; the choice is not exposed in the result or the timeline — **new**, filed as #1187 (Rehearsal reads it from the model traffic) |
| skill snippet delivery | the recipe the model actually gets | cut to about 120 tokens in a plain SDK turn (`skills_tokens=120`); the Checks section never arrives (rules the Skill Card repeats do) — **new**, filed as #1184 and confirmed by the maintainers, who also found the plan phase leaves checks out by design; the headline finding, the same in every live turn |
| provider presets | Cerebras / Groq / Gemini / Cortensor Portal / custom | Cerebras' free trial ran eight full rehearsals at 15 s pacing (throttled calls were retried); Groq's free tier (8K tokens/min) is below one answer turn (~8K prompt tokens measured) — practical note |

## Cortensor-specific

- `--provider cortensor-portal` targets Cortensor's hosted, OpenAI-compatible gateway
  (`https://api.cortensor.app/v1`, model `oss-20b`). We did not have Portal access while building;
  the preset follows OpenMinion's own `cortensor-portal` setup preset and is **untested**.
- The default live provider runs `gpt-oss-120b`, from the same open-weight family Cortensor serves
  (`gpt-oss-20b` is available through `--provider groq`).
