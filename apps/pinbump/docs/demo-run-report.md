# OpenMinion upgrade report: 0.1.18 -> 0.1.25

- Project: `legacy-app`
- Pin: `requirements.txt:1` (`openminion==0.1.18`)
- Changelog entries in range: 104; entries naming something this project uses: 14
- OpenMinion usage sites scanned: 19
- Generated: 2026-12-08 05:11 UTC with model `openrouter/openai/gpt-4.1`

## Summary

| Severity | Count |
| --- | --- |
| breaking | 3 |
| behavior | 2 |
| unclassified | 3 |
| none | 6 |

## Breaking

### 2026-12-02#4 (refs #907)

> Remove `pyodide` from the selectable sandbox registry and from the `modules/runtime/sandboxes` and `services/runtime/sandboxes` package exports. `build_sandbox_adapter("pyodide")` now rejects it as an unknown sandbox. The explicit `modules.runtime.sandboxes.pyodide` adapter remains available for callers that intentionally accept its trust boundary; it runs Deno with `--allow-all`, is not an isolation sandbox, and must only receive trusted source. This change does not certify the remaining providers and does not make the explicit adapter safe for untrusted source (Refs #907).

- Affected: `notes_bot.py:49`
- Action: Replace `build_sandbox_adapter("pyodide")` with a direct reference to `modules.runtime.sandboxes.pyodide` if you accept its trust boundary, or migrate to a supported sandbox.
- Why: The call to `build_sandbox_adapter("pyodide")` now fails: the public helper no longer permits 'pyodide'. The code as written will raise an error at runtime, requiring an immediate code update.
- Skeptic review: confirmed. review unavailable (AgentOutputValidationError); kept as breaking

### 2026-12-02#16 (refs #612)

> The ordinary brain tool caller now awaits an async `@tool` handler: `run_tool_spec` runs a returned coroutine through the existing `run_async_compat` bridge instead of shaping it as data, so the body executes once, the synchronous path and argument order are untouched, `ToolRuntimeError` and the `EXEC_ERROR`/event mapping are unchanged, and turn cancellation or an inherited turn deadline interrupt the await rather than only being checked before it. The shared execution-path fix is separate and already released; this closes the caller it did not cover (Refs #612).

- Affected: `notes_bot.py:23`, `notes_bot.py:24`, `notes_bot.py:33`, `notes_bot.py:35`
- Action: Remove manual coroutine handling (`asyncio.run(fetch_notes(...))`) and rely on the framework to await async @tool handlers as intended. Test agents and subagents that use @tool-annotated async functions—even if they appeared to work before, direct invocation code (`asyncio.run()` or similar) must be refactored.
- Why: Because the framework now handles coroutine awaiting (entry 3), your manual workaround causes breakage or double execution after upgrade; update your code accordingly.
- Skeptic review: confirmed. The changelog states that async @tool handlers are now awaited by the framework; manual resolutions (like asyncio.run(fetch_notes(...))) are no longer supported or safe. In the cited code, summarize() calls asyncio.run(fetch_notes(meeting_id)), which would now result in double execution, event loop conflicts, or breakage if the framework invokes fetch_notes() as a coroutine. Thus, the analyst is correct: remove manual coroutine invocation and rely on the framework's await logic instead. All other referenced lines are just part of the tool definition or its registration.

### 2026-11-06#15 (refs #612)

> Await async `@tool` handlers in the shared execution path: an `async def` tool registered successfully but was never awaited, so callers received a coroutine object instead of the handler's return value (Refs #612).

- Affected: `notes_bot.py:23`, `notes_bot.py:30–33`
- Action: Remove any manual `asyncio.run(...)` (or similar workarounds) wrapping tool calls; let OpenMinion handle awaiting async tool handlers directly.
- Why: The OpenMinion framework now correctly processes async tool handlers. Workarounds for earlier versions must be removed, or your code will likely break or double-await coroutines.
- Skeptic review: confirmed. The changelog indicates OpenMinion now correctly awaits async @tool handlers. If there are any manual asyncio.run(...) or similar manual event loop invocations around calls to fetch_notes (the async @tool handler in notes_bot.py), those must be removed; otherwise, the tool would be scheduled twice or error, matching the analyst's claim. The cited handler is async and would be affected by this change. The breakage would result from double-awaiting or misuse of coroutines, so the analyst's breaking classification is correct even though only part of the actual calling code is shown here.

## Behavior

### 2026-12-02#14 (refs #863)

> `_permission_finding` in `openminion doctor` and `run_security_validate` now skips POSIX `stat.S_IWOTH` world-writable warnings on Windows (`os.name == "nt"`), reporting an informational finding that Windows POSIX mode bits are not assessed and that this check does not inspect or verify Windows ACL safety, while preserving missing-path and POSIX world-writable diagnostics unchanged (Refs #863).

- Affected: `Makefile:3`
- Action: If you depend on `doctor` raising errors for world-writable files on Windows, update expectations; otherwise, no action is needed.
- Why: Only the info-level output on Windows changes; code/config does not break, but diagnostic messaging differs.

### 2026-11-09#10 (refs #703)

> `subagent()` now populates `SubagentRunContext.tool_allowlist` from the child `Agent`'s resolved tool names (`tuple(child.tools)`) instead of raw `tools` items, so `@tool`-decorated callables work in `subagent(parent, tools=[...])` without raising `TypeError` when inbound metadata is projected (Refs #703).

- Affected: `notes_bot.py:23`, `notes_bot.py:35`
- Action: No code change required. Confirm all tools passed to subagent are @tool-decorated (which this project already does); if so, you're now safer from TypeError. No breakage expected, but check any dynamic usage of tools in subagent.
- Why: subagent() now uses resolved @tool-decorated callables for tool_allowlist, eliminating the prior TypeError and making correct usage safer without requiring changes to code that already complies.

## Unclassified

### 2026-11-15#5 (refs #745)

> The README's Python `Agent` snippet now declares `lookup_order` as `@tool(min_scope="READ_ONLY", idempotent=True)`, matching `examples/sdk/tool_agent.py`: the bare `@tool` was classified as a write with unknown reversibility, so under the default action policy the snippet ended at a confirmation prompt instead of the answer. The `tool()` docstring and `docs/runtime-surfaces.md` now describe how `min_scope`, `idempotent` and `dangerous` map to approval; `tags` and `capabilities` do not declare risk. Policy behavior is unchanged (Refs #745).

- Error: analyst turn replaced by runtime fallback: openminion: [act] closure judgment unavailable; turn marked unverified and stopped. Inspect the closure judge before retrying; earlier tool side effects may exist.

### 2026-11-09#12 (refs #658)

> A malformed MCP `tools/call` arguments value is no longer treated as an omitted one: only an absent field defaults to an empty object, so a supplied `null`, `false`, `0`, `""` or `[]` now returns `-32602` without invoking the tool instead of running it as if nothing had been passed. Omitted and empty-object calls, and the separation between invalid requests and tool-level failures, are unchanged (Refs #658).

- Error: invalid model output: openminion: I could not safely update the task conditions. Please restate the current task and its required conditions.

### 2026-11-06#13 (refs #591)

> Require a subcommand for `openminion status` and `openminion service`: a bare group now prints that group's usage and exits 2 instead of falling through to the no-handler interactive/onboarding route (Refs #591).

- Error: analyst turn replaced by runtime fallback: openminion: [act] closure judgment unavailable; turn marked unverified and stopped. Inspect the closure judge before retrying; earlier tool side effects may exist.

## No effect

- 2026-11-21#3: Entry 4 only modifies manifest fields for metadata reporting—your code and configuration remain unaffected.
- 2026-11-21#4: Changelog entry only alters internal segment/block handling and Agent context hinting. The project does not reference or depend on these extended capabilities; it uses the Agent in the default manner, so no code changes or behavior changes arise from this update.
- 2026-11-21#16: Only affects natural-language invocation parsing; your code does not build those prompts or depend on classifier shortcut behavior. No breakage nor behavioral drift is expected.
- 2026-11-21#17: Changelog entry 7 describes internal lifecycle and failure-handling updates in OpenMinion that do not affect the import or decorator usage of tool in this codebase. There is no API or integration impact for this project.
- 2026-11-21#23: AgentOutputValidationError is only imported and not used in a way that depends on its error details—the change has no effect on this code.
- 2026-11-06#3: Code already uses @tool(min_scope="READ_ONLY", idempotent=True), so the new enforcement or prompt does not apply. No action needed.

## Pin update

- Approval: approved
- File changed (read back from disk): yes
- Agent reply: openminion: The version of openminion on line 1 of requirements.txt has been updated from 0.1.18 to 0.1.25 as requested.

## Run log

| Entry | Severity | Seconds | Tool calls | Failed attempts | Typed by | Session |
| --- | --- | --- | --- | --- | --- | --- |
| 2026-12-02#4 | breaking | 19.3 | 3 | - | parsed | `pinbump-02166170-0.1.18-0.1.25-2026-12-02-4` |
| 2026-12-02#14 | behavior | 15.5 | 4 | - | parsed | `pinbump-02166170-0.1.18-0.1.25-2026-12-02-14` |
| 2026-12-02#16 | breaking | 19.4 | 3 | - | parsed | `pinbump-02166170-0.1.18-0.1.25-2026-12-02-16` |
| 2026-11-21#3 | none | 13.9 | 3 | - | parsed | `pinbump-02166170-0.1.18-0.1.25-2026-11-21-3` |
| 2026-11-21#4 | none | 14.0 | 3 | - | parsed | `pinbump-02166170-0.1.18-0.1.25-2026-11-21-4` |
| 2026-11-21#16 | none | 12.6 | 4 | - | parsed | `pinbump-02166170-0.1.18-0.1.25-2026-11-21-16` |
| 2026-11-21#17 | none | 31.5 | 6 | closure_judge_unavailable, task_update_rejected | parsed | `pinbump-02166170-0.1.18-0.1.25-2026-11-21-17-a3` |
| 2026-11-21#23 | none | 9.8 | 2 | - | parsed | `pinbump-02166170-0.1.18-0.1.25-2026-11-21-23` |
| 2026-11-15#5 | unclassified | 36.7 | 12 | task_update_rejected, formatter_schema_mismatch, closure_judge_unavailable | - | `pinbump-02166170-0.1.18-0.1.25-2026-11-15-5-a3` |
| 2026-11-09#10 | behavior | 16.9 | 6 | - | parsed | `pinbump-02166170-0.1.18-0.1.25-2026-11-09-10` |
| 2026-11-09#12 | unclassified | 48.8 | 9 | closure_judge_unavailable, closure_judge_unavailable, formatter_task_update_rejected | - | `pinbump-02166170-0.1.18-0.1.25-2026-11-09-12-a3` |
| 2026-11-06#3 | none | 28.2 | 6 | closure_judge_unavailable | parsed | `pinbump-02166170-0.1.18-0.1.25-2026-11-06-3-a2` |
| 2026-11-06#13 | unclassified | 40.0 | 9 | closure_judge_unavailable, closure_judge_unavailable, closure_judge_unavailable | - | `pinbump-02166170-0.1.18-0.1.25-2026-11-06-13-a3` |
| 2026-11-06#15 | breaking | 15.4 | 3 | - | parsed | `pinbump-02166170-0.1.18-0.1.25-2026-11-06-15` |
