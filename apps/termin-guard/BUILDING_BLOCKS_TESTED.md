# Building Blocks Tested — OpenMinion 0.1.27

Environment: Linux, Python 3.12.3, `openminion==0.1.27`, pytest.
Executable evidence: `tests/test_sdk.py`, `tests/test_core.py` (9 tests),
`docs/live-run-1.txt`.

| Block | Surface | Status | Observation |
|---|---|---|---|
| Agent execution | `Agent(runtime, tools=[...]).run()` | Worked | Returns structured result with run/session/stats. |
| Providers | `OpenAIProviderConfig` zero-key base_url; `CortensorProviderConfig` | Worked / config-only | Zero-key OpenAI-compatible routing runs a real model. Cortensor provider config builds; no Portal key available, so no live Cortensor completion claimed. |
| Tools | `@tool(min_scope="READ_ONLY", idempotent=True)`, `@tool(dangerous=True)` | Worked | Auto args model from type hints; `tool_decl` attached. READ_ONLY check tool vs dangerous write tool classify as documented in the decorator docstring. |
| Permissions | `approval_callback` | Worked | Report write only proceeds with `--approve-writes`; default callback denies. |
| Sessions | `session_id` + `resume=True` | Wired | Passed through `agent.run`; durable store under `.termin-guard-data`. |
| Skills | `skills/termin-guard/SKILL.md` | Bundled | Operational skill spec shipped with repo. |
| Diagnostics | `python -m termin_guard doctor` | Worked | Prints SDK version, agent catalog, tool decls without a model call. |

## Bugs / rough edges found (reproducible)

1. **Empty config fails late.** `APIRuntime.from_config(config=OpenMinionConfig(), ...)`
   raises `ConfigValidationError: OpenMinionConfig.agents is empty...`
   Expected: constructor or docs quickstart to say a catalog is mandatory.
   Covered by `test_empty_config_rejected`.
2. **Profile `name` silently becomes the profile id.**
   `agents={"termin-guard": AgentProfileConfig(name="TerminGuard", ...)}` then
   `Agent(agent_id="termin-guard")` fails with
   `UnknownProfileError: Unknown agent profile 'TerminGuard'. Valid profiles: 'termin-guard'.`
   The error names a profile the user never typed as an id. Workaround: keep
   `name` equal to the dict key.
3. **Default turn timeout (90s) is shorter than slow free providers.**
   First live run died with `TurnTimeoutError: Turn execution timed out after
   90.00 seconds` even though provider `timeout_seconds=180`. Fix used:
   `agent.run(..., timeout_seconds=1200)`. The two timeouts should be reconciled
   or the turn default should derive from provider timeout.
4. **`NO_PROXY` IPv6 entries break provider HTTP in proxied environments.**
   With `NO_PROXY=...,::1,[::1],...` the provider call failed with
   `ProviderError: ... InvalidURL: Invalid port: ':1]'`. Workaround:
   `NO_PROXY=localhost,127.0.0.1`. Likely httpx proxy parsing; SDK could
   sanitize or surface a clearer error.
5. **Native tool calls vs zero-key endpoint.** With default
   `tool_call_strategy="hybrid"`, upstream rejected tool-bearing requests
   HTTP 400 `Invalid model or alias: "openai/gpt-6-luna:classic"` (reproduced
   with plain curl, all aliases; plain chat works). Fix: 
   `tool_call_strategy="fallback"` plus proxy normalization (strip native
   tools, fold system/tool roles to user — system role alone reproduces the
   400 with curl). Also: one agent
   turn made 10+ LLM calls, so a 1-reply/45s free tier needs pacing + a long
   turn timeout — documented in README.
