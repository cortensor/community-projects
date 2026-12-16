# Repro scripts for OpenMinion 0.1.25 findings

Each script is minimal and prints what it observed, including
`result.thread_id` / `result.run_id` where a result object exists (the
typed-output failures raise instead, and the exception carries no IDs).
Echo-provider repros need no API key. Real-model repros need the env vars from the main README
(`EVIDENCE_DESK_BASE_URL`, `EVIDENCE_DESK_MODEL`, `EVIDENCE_DESK_API_KEY`);
they use this project's config builder so the same provider setup applies.

| Script | Provider | Finding |
| --- | --- | --- |
| `echo_forced_tools.py` | echo | `forced_tools` is silently a no-op on the echo provider: the tool is never called and `stats.tool_calls == 0`, with no warning. |
| `echo_typed_output.py` | echo | `output_type` + echo raises `AgentOutputValidationError` on the echoed text instead of a clear "echo cannot do structured output" signal. |
| `forced_write_approval.py` | real model | `forced_tools` + a `WRITE_SAFE` tool: `approval_callback` is never invoked, the tool never runs, reply is "I could not safely update the task conditions...". Removing `forced_tools` makes approval work (deny and allow both verified). |
| `subagent_tool_envelope.py` | real model | A `subagent` that inherits the parent's tools can return a blocked `[system: UNEXECUTABLE_TOOL_ENVELOPE]` reply. Passing `tools=[]` explicitly fixes it. |
| `typed_policy_prompt.py` | real model | A typed-output prompt starting with "Approve ..." can be routed into a policy-confirmation reply instead of JSON, failing validation. Neutral phrasing works. |
| `config_name_profile.py` | echo | Setting `agents.default.name` to anything other than the profile key raises `UnknownProfileError`, although `name` reads like a display name. |
| `orchestration_overhead.py` | real model | One trivial tool turn measured via `result.stats`: several LLM calls / many input tokens, no documented lean mode. |
| `result_text_markup.py` | echo | `result.text` is prefixed `"<agent-name>: "` even for programmatic use. |
| `doctor_log_flood.py` | echo | `openminion doctor` emits dozens of INFO bootstrap lines on stderr alongside its short report. |

Observed on openminion 0.1.25, Python 3.12 (SDK floor is Python 3.11+),
December 2026. Real-model
observations used DeepSeek V4.1 Flash through an OpenAI-compatible gateway.
