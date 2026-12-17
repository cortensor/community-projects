# Building blocks tested

## What works and what is broken, by release

36 probes in `probes/` cover the 10 building blocks the hackathon names. Each probe tests one behaviour and runs on every released wheel from 0.1.10 to 0.1.27 plus `dev`, 2 runs per cell, in a fresh venv with a fresh `OPENMINION_HOME` and a scripted offline provider (no network, no real model). The numbers below are from Linux CI run [50053945600](https://github.com/Dakshhhhh-ops/fixwatch/actions/runs/50053945600), with `dev` at fb0095b. The full probe x version table is [BLOCKS_MATRIX.md](BLOCKS_MATRIX.md), and every cell's exit codes and output tails are in `results/blocks/<probe>.json`.

On 0.1.27, 33 of the 36 probes pass. The other 3 fail on every release from 0.1.10 to 0.1.27 and on `dev`, so they were never fixed. No probe regressed: nothing that passed on one release failed on a later one.

| Block | Probes | PASS on 0.1.27 | All probes pass since | Broken on 0.1.27 |
|---|---|---|---|---|
| agent | 4 | 4/4 | 0.1.10 | none |
| models | 4 | 3/4 | not yet | `models__custom_provider_error_code_kept` ([BUG_REPORTS.md](BUG_REPORTS.md) report 4) |
| tools | 4 | 4/4 | 0.1.18 | none |
| permissions | 3 | 3/3 | 0.1.10 | none |
| sessions | 4 | 4/4 | 0.1.26 | none |
| memory | 4 | 4/4 | 0.1.10 | none |
| skills | 3 | 3/3 | 0.1.10 | none |
| tasks | 3 | 3/3 | 0.1.15 | none |
| delegation | 4 | 3/4 | not yet | `delegation__subagent_keeps_parent_profile` ([openminion#949](https://github.com/openminion/openminion/issues/949)) |
| diagnostics | 3 | 2/3 | not yet | `diagnostics__capability_report_selected_provider` ([BUG_REPORTS.md](BUG_REPORTS.md) report 7) |

"All probes pass since" is the first release where every probe in the block passes. Fixes seen along the way:

- tasks: a scheduled task is listed and shown consistently from 0.1.15 (`tasks__schedule_then_list_and_show`, FAIL on 0.1.10 to 0.1.14).
- sessions: `thread_id` continuation, a fresh thread per new turn, and history across a new runtime work from 0.1.17 (the probes could not run or the API was missing before that). `resume=True` arrived in 0.1.26.
- tools: positional-only arguments of a `@tool` function are passed from 0.1.18 (`tools__positional_only_args`, FAIL on 0.1.10 to 0.1.17).
- models: provider config from `agents.json` and the provider `timeout_seconds` are honoured from 0.1.18 (earlier releases could not run these probes).
- delegation: subagent tools are scoped to the child and cleaned up from 0.1.20 (the probe could not run before that), and a typed handoff output reaches the parent as JSON from 0.1.21 (`delegation__handoff_typed_output_returned`, FAIL on 0.1.10 to 0.1.20).

## The three broken behaviours

`delegation__subagent_keeps_parent_profile`: a subagent created with `subagent()` drops the parent's `agent_id` and runs on the default profile. On 0.1.27 the parent ran as `beta` and the child as `openminion`, with `child.agent_id=None`. This is upstream [#949](https://github.com/openminion/openminion/issues/949). Workaround: set `child.agent_id = parent.agent_id` before running the child.

`models__custom_provider_error_code_kept`: a provider that raises the public `openminion.ProviderError` loses its code and details. An `AUTH_ERROR` with a `request_id` reaches the caller as `PROVIDER_ERROR` with `{'reason_code': 'provider_error'}`, and the provider is called 9 times because that code is retryable. Built-in providers raise the internal `LLMCtlError`, which keeps the code (`models__provider_error_code_kept` passes), so this hits provider plugins and in-process providers. No upstream issue found; drafted as [BUG_REPORTS.md](BUG_REPORTS.md) report 4. Workaround: none in the public API. Raising `LLMCtlError` the way the built-in providers do keeps the code, but that type is internal.

`diagnostics__capability_report_selected_provider`: `capability_report()` lists the provider that is serving turns as `enabled: false` with `blocked_reason: "blocked by the effective provider allowlist"`, although no allowlist is configured. On 0.1.27 the turn was served by `echo` while `effective_enabled` was `[]`. No upstream issue found; drafted as [BUG_REPORTS.md](BUG_REPORTS.md) report 7. Workaround: treat `effective_enabled == []` as "all allowed", or read the provider from a real run's `metadata["provider"]`.

## Reproduce

Run one probe on one release, then rebuild the report:

```
uv run fixwatch matrix --source blocks --issue <probe> --versions 0.1.27 --repeats 1
uv run fixwatch report --source blocks
```

`<probe>` is a file name in `probes/` without `.py`, for example `delegation__subagent_keeps_parent_profile`. A stored cell is not re-run, so delete `results/blocks/<probe>.json` first to get a fresh result. The report writes `BLOCKS_MATRIX.md`.

## How Fixwatch itself uses the SDK

This part is about Fixwatch's own two agents, the extractor and the summarizer, on OpenMinion 0.1.27 (PyPI), Python 3.12 via uv, Windows 11, with local Ollama `qwen3:8b` (RTX 4050, 6 GB). There was no Portal key, so the Cortensor Portal was not tested.

Where an upstream issue already exists, the finding links it. Nothing below was re-filed. Drafts of the new findings, in steps / expected / actual form, are in [BUG_REPORTS.md](BUG_REPORTS.md).

The timings and token counts for the ad hoc runs below (structured output, tools, providers) are from single runs on 2026-12-15. Those ad hoc scripts and their output were not kept. They are separate from the block probes above, which are committed with their results.

The agents use six of the blocks directly. Memory, skills, tasks and delegation are covered by the probes above, not by the agents.

| Building block | In Fixwatch's agents | Evidence |
|---|---|---|
| Agent execution | used | `Agent(...).run_stream()` once per issue, plus up to 2 feedback turns (`fixwatch/extract.py`) |
| Models | used | local Ollama `qwen3:8b` through `openminion setup --provider ollama`; the Cortensor Portal was not tested |
| Tools | used | extractor: `read_fix` (READ_ONLY) and `try_check` (`dangerous=True`); summarizer: `read_result` and `list_issues` (READ_ONLY) and `write_draft` (`dangerous=True`); all `@tool` functions |
| Permissions | used | `approval_callback` gates every `try_check` run (approvals stored in `.fixwatch/approved.json`) and every `write_draft` call (logged in `data/summarize_log.json`) |
| Sessions | used | one `session_id` per issue; `thread_id=` follow-ups were tried and dropped (Sessions row below) |
| Memory | turned off | `runtime.memory_enabled: false` after it ran implicitly (Memory row below); the 4 memory probes pass on every release |
| Skills | probed only | the agents need only two or three tools each; the 3 skills probes pass on every release |
| Tasks | probed only | re-runs are a CI job (`.github/workflows/matrix.yml`), not an OpenMinion task; the 3 tasks probes pass from 0.1.15 |
| Delegation | probed only | the extractor and the summarizer are separate agents started by separate commands; 3 of the 4 delegation probes pass on 0.1.27, and #949 is still broken |
| Diagnostics | used | each run's `result.stats` is summed per issue, a `ProviderError` code ends the issue and is recorded, and streamed events go to `data/traces/`; `fixwatch doctor` runs `openminion doctor` in all 22 cached venvs (0.1.4 to 0.1.27 and dev) and stores the result in `data/diagnostics.json`; 2 of the 3 diagnostics probes pass |

| Block | How Fixwatch uses it | Worked | Rough edges hit (with evidence) |
|---|---|---|---|
| Agent execution | `Agent(...).run_stream()` per issue (and `Agent(...).run()` for `fixwatch summarize`), with a session id per issue (`fixwatch/extract.py`). Each run's `result.stats` (input/output tokens, LLM calls, tool calls, tool errors, duration) is summed per issue in `data/extract_log.json`. | yes | See the provider timeouts below. |
| Structured output | Tried `output_type=` (pydantic) on a probe agent and on the first extractor. Not used in the shipped extractor: `CheckScript` is built by the model-free `decide()` from recorded tool runs. | yes on the probe, once the JSON shape was spelled out in `instructions` | With `instructions="Return JSON with string fields decision and reason."` and `output_type=R`, the reply was `'openminion: I am ready t...with the demonstration.'` and `AgentOutputValidationError` was raised. That one reply shows two known issues: the schema is not shown to the model (#853), and there is an `openminion: ` text prefix (#1022). Fixwatch's combination, Ollama plus custom `@tool`s plus `output_type`, is also the one in #1024, where the JSON schema is not passed. Spelling out the literal JSON shape in the instructions fixed it: valid output, 3 LLM calls, 5,966 input tokens, 17.2 s. It was dropped from the tool-using agent because, combined with tools, the tool was never called (next row). |
| Tools | `read_fix` as `@tool(min_scope="READ_ONLY", idempotent=True)` (fix PRs plus the maintainer's last comment, from `data/fixes.json`) and `try_check` as `@tool(dangerous=True)` | yes | A trivial test (`add` READ_ONLY plus `mul` dangerous) called both tools in 7 LLM calls, 14,622 input tokens, 47.9 s. In the first extractor, with tools plus `output_type` on a long issue prompt, qwen3:8b never called the tool. Adding `forced_tools=["try_check"]` changed nothing (no approval was ever requested), which matches #909 / #724. [#1213](https://github.com/OpenMinion/openminion/issues/1213), filed 2026-12-16, reports the same symptom from another setup: `forced_tools` with a `WRITE_SAFE` tool on 0.1.25 and a hosted model, where `approval_callback` was never called and the tool never ran, intermittently. The shipped extractor drops `output_type` and trims fix proposals out of the issue text, and then the tool is called. When the model still writes the script into its reply instead of calling the tool, Fixwatch runs that script through the same approval gate and marks it `by: fixwatch` (`run_reply_code`). That is a workaround, not SDK behaviour. |
| Permissions / approvals | `approval_callback(tool_name, args, approval_id)`. Approvals are stored keyed by sha256(version + script). A version that isn't a known release or `dev` is denied. An `--auto-approve` entry never stands in for a human approval. | yes | The callback fired for the `dangerous=True` tool and not for the READ_ONLY one, as documented. The approval gate decides whether code runs. It does not sandbox it: Fixwatch adds an allowlisted environment, `python -I` and a fresh temp home itself. |
| Sessions / threads | One `session_id` per issue. Feedback rounds first used `agent.run(..., thread_id=result.thread_id)`. | no | On 0.1.27 with Ollama, both follow-up turns on the same thread returned the canned text `openminion: I could not safely update the task conditions. Please restate the current task and its required conditions.` as a normal reply, with no error raised. Same class as #804 / #870 / #1129. Shipped workaround: each feedback round is a fresh turn that carries the previous script and its real output (`extract.py`, the `FEEDBACK_ROUNDS` loop). |
| Providers | `openminion setup --provider ollama --model qwen3:8b --no-chat` | setup yes | The first extractor run ended with `ProviderError` code `TIMEOUT`. `OllamaProviderConfig.timeout_seconds` defaults to 60 s (`openminion/base/config/providers.py`), which is too short for a tool-using turn on a local 8B model. Known: #898. Workaround: `provider_config_overrides.timeout_seconds: 600` in agents.json. With that set and `forced_tools=["try_check"]`, the run still ended with `TIMEOUT` after 4 min 39 s (18:47:46 to 18:52:25). That matches `brain_turn_timeout_seconds: 300` in the agents.json that `openminion setup` writes, which `Agent.run(timeout_seconds=900)` does not extend. Known: #770. Workaround: set `brain_turn_timeout_seconds` in the config. |
| Provider config for a 6 GB local model | `ollama/Modelfile` (`qwen3:8b` with `num_ctx 12288`, created as `qwen3-8b-12k`), `tool_call_strategy: hybrid` and `memory_enabled: false` in the `agents.json` that `openminion setup` writes (here under `OPENMINION_HOME=.omhome`) | yes, as config | Context: Ollama picked `default_num_ctx=4096` from VRAM, and its log shows 109 of the 356 requests during the 15 Dec extractor runs cut to 2,050 tokens (`truncating input prompt limit=2050`), with no error or warning reaching `Agent.run`. `OllamaProviderConfig` has no `num_ctx` field and the adapter sends only temperature, top_p, num_predict and stop. Known: #725. Workaround: the Modelfile. Tool calls: `OllamaProviderConfig.tool_call_strategy` defaults to `"fallback"` (the other providers default to `hybrid` or `native`). Fallback sends no `tools` payload, and its text instruction lists only tool names and descriptions, so the model never sees the argument schema (`build_fallback_tool_call_instruction`). Switched to `hybrid`. Memory: see the Memory row. Only #384 was re-run after these changes, so their effects can't be separated: before, 7 LLM calls and no `try_check` call; after, 16 LLM calls and 3 `try_check` runs, still not proved (BUG_REPORTS.md, report 2). |
| Extractor end to end | `fixwatch extract` on single issues | partly | Runs end to end and the approval gate and accept rule hold, but it proved 0 of 6 issues on local `qwen3:8b`: scripts crashed on invented names. See README, "Extractor result so far". |
| Summarize agent | `fixwatch summarize` (`fixwatch/summarize.py`): `Agent(...).run()` with `read_result` and `list_issues` as READ_ONLY tools and `write_draft` as `@tool(dangerous=True)` behind the same `approval_callback`. `list_issues` returns 12 issues per page with a `next_offset`, because the SDK cuts a tool-result list after 16 items. A model-free fact checker compares every issue, version and PR number in the draft with the stored results and rejects the draft on any mismatch. | yes | The logged run (`data/summarize_log.json`) was ACCEPTED: 36 issues, 9 LLM calls, 39,961 input tokens, 21.2 minutes on `qwen3:8b`, with the one approval given by `--auto-approve`. Before paging, the model saw 16 items and the string `...[20 more item(s)]`, copied the marker into its draft and left out 20 of 36 issues; the fact checker rejected that draft (BUG_REPORTS.md, report 5). The accepted run's final reply was `closure judgment unavailable` although `write_draft` had succeeded (report 6). |
| Memory | Not used on purpose. Turned off with `runtime.memory_enabled: false` | no (memory ran implicitly until turned off) | Fixwatch never wrote memory, but `memory_enabled` defaults to `true`, and the SDK wrote it anyway: after the first extractor runs, `memory.db` held 86 records, 25 of them `post_completion_critique` notes scoped to the whole agent (`agent:openminion`), not the session. They were fed into later prompts (43 of 58 `memory.context.built` events carried records, up to 20), so notes about #474, #484 and #612 showed up while extracting other issues. Related: #1080, #925. Workaround: memory off, old `memory/` folder moved aside. There is also no public Python write path (#1166), so verdict history lives in `results/<source>/<issue>.json`. |
| Diagnostics (`openminion doctor`) | `fixwatch doctor` (`fixwatch/doctor.py`) runs `openminion doctor` in each cached venv and keeps status, counts and the checks that are not ok, with home paths scrubbed | yes | All 22 venvs report `ok` with 0 failures. 0.1.4 to 0.1.24 give 20 ok and 5 warnings: identity profile missing, `agents.json` and `state` world-writable, the untrusted-content boundary posture, and the security summary. From 0.1.25 there are 22 ok and 3 warnings, because the two world-writable warnings are gone. The world-writable warnings came from a Windows run, and may reflect how Windows ACLs are read rather than real permissions. |

The memory findings above are from Fixwatch's own runs with memory on by default. The memory probes test the documented behaviour in isolation (write then recall in a new session, `memory_enabled=false` keeps facts out of the prompt, notes and critiques stay with their agent), and all 4 pass on every release from 0.1.10. They do not contradict the leak in the Memory row: there the critiques were scoped to the same agent id across sessions, which is what the probe's agent-level isolation allows.

The same goes for the Sessions row. The session probes show that `thread_id` keeps history from 0.1.17 on, with a scripted provider. The canned "could not safely update the task conditions" reply came with `qwen3:8b`, which the probes do not use.
