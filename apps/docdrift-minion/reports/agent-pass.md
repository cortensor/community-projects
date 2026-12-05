# Drift report

openminion 0.1.25: 1 files, 28 checks: 26 OK, 2 MISSING.

## Not OK

    ../openminion-src/docs/building-agentic-applications.md:- [model] check_signature(openminion.Agent.run, ['prompt', 'timeout_seconds']) -> MISSING: openminion.Agent.run has no parameter ['prompt']; it has ['self', 'message', 'session_id', 'thread_id', 'timeout_seconds', 'approval_callback', 'cancel_event']
    ../openminion-src/docs/building-agentic-applications.md:- [model] check_import(openminion.ToolDependencyDecl) -> MISSING: openminion has no attribute 'ToolDependencyDecl'

## `../openminion-src/docs/building-agentic-applications.md`

    ../openminion-src/docs/building-agentic-applications.md:33 [scan] check_import(openminion.Agent) -> OK: openminion.Agent is a type
    ../openminion-src/docs/building-agentic-applications.md:33 [scan] check_import(openminion.ProviderError) -> OK: openminion.ProviderError is a type
    ../openminion-src/docs/building-agentic-applications.md:33 [scan] check_import(openminion.TurnTimeoutError) -> OK: openminion.TurnTimeoutError is a type
    ../openminion-src/docs/building-agentic-applications.md:52 [scan] check_import(openminion.api.APIRuntime) -> OK: openminion.api.APIRuntime is a type
    ../openminion-src/docs/building-agentic-applications.md:- [model] check_import(openminion.Agent) -> OK: openminion.Agent is a type
    ../openminion-src/docs/building-agentic-applications.md:- [model] check_import(openminion.ProviderError) -> OK: openminion.ProviderError is a type
    ../openminion-src/docs/building-agentic-applications.md:- [model] check_import(openminion.TurnTimeoutError) -> OK: openminion.TurnTimeoutError is a type
    ../openminion-src/docs/building-agentic-applications.md:- [model] check_import(openminion.api.APIRuntime) -> OK: openminion.api.APIRuntime is a type
    ../openminion-src/docs/building-agentic-applications.md:- [model] check_import(openminion.tools) -> OK: openminion.tools is a module
    ../openminion-src/docs/building-agentic-applications.md:- [model] check_import(openminion.tool) -> OK: openminion.tool is a function
    ../openminion-src/docs/building-agentic-applications.md:- [model] check_signature(openminion.api.APIRuntime.from_config_path, ['config_path']) -> OK: openminion.api.APIRuntime.from_config_path accepts ['config_path']
    ../openminion-src/docs/building-agentic-applications.md:- [model] check_signature(openminion.Agent.run, ['prompt', 'timeout_seconds']) -> MISSING: openminion.Agent.run has no parameter ['prompt']; it has ['self', 'message', 'session_id', 'thread_id', 'timeout_seconds', 'approval_callback', 'cancel_event']
    ../openminion-src/docs/building-agentic-applications.md:- [model] check_signature(openminion.api.APIRuntime.submit_turn, ['payload']) -> OK: openminion.api.APIRuntime.submit_turn accepts ['payload']
    ../openminion-src/docs/building-agentic-applications.md:- [model] check_import(openminion.api.RuntimeTurnHandle) -> OK: openminion.api.RuntimeTurnHandle is a type
    ../openminion-src/docs/building-agentic-applications.md:- [model] check_import(openminion.api.TurnChunk) -> OK: openminion.api.TurnChunk is a type
    ../openminion-src/docs/building-agentic-applications.md:- [model] check_import(openminion.api.TurnResponse) -> OK: openminion.api.TurnResponse is a type
    ../openminion-src/docs/building-agentic-applications.md:- [model] check_import(openminion.api.TurnError) -> OK: openminion.api.TurnError is a type
    ../openminion-src/docs/building-agentic-applications.md:- [model] check_import(openminion.AgentRunResult) -> OK: openminion.AgentRunResult is a type
    ../openminion-src/docs/building-agentic-applications.md:- [model] check_cli(openminion plugins --help) -> OK: `openminion plugins` exists with --help
    ../openminion-src/docs/building-agentic-applications.md:- [model] check_signature(openminion.api.RuntimeTurnHandle.resolve_approval, ['approval_id', 'decision']) -> OK: openminion.api.RuntimeTurnHandle.resolve_approval accepts ['approval_id', 'decision']
    ../openminion-src/docs/building-agentic-applications.md:- [model] check_signature(openminion.api.RuntimeTurnHandle.cancel, []) -> OK: openminion.api.RuntimeTurnHandle.cancel accepts []
    ../openminion-src/docs/building-agentic-applications.md:- [model] check_signature(openminion.api.RuntimeTurnHandle.result, []) -> OK: openminion.api.RuntimeTurnHandle.result accepts []
    ../openminion-src/docs/building-agentic-applications.md:- [model] check_signature(openminion.api.RuntimeTurnHandle.stream, []) -> OK: openminion.api.RuntimeTurnHandle.stream accepts []
    ../openminion-src/docs/building-agentic-applications.md:- [model] check_cli(openminion config init --help) -> OK: `openminion config init` exists with --help
    ../openminion-src/docs/building-agentic-applications.md:- [model] check_signature(openminion.Agent.run, ['message', 'timeout_seconds']) -> OK: openminion.Agent.run accepts ['message', 'timeout_seconds']
    ../openminion-src/docs/building-agentic-applications.md:- [model] check_import(openminion.modules.tool.runtime.plugins) -> OK: openminion.modules.tool.runtime.plugins is a module
    ../openminion-src/docs/building-agentic-applications.md:- [model] check_import(openminion.ToolDependencyDecl) -> MISSING: openminion has no attribute 'ToolDependencyDecl'
    ../openminion-src/docs/building-agentic-applications.md:- [model] check_import(openminion.tools.ToolDependencyDecl) -> OK: openminion.tools.ToolDependencyDecl is a type

Model notes:

    openminion: The task, messages and tool schemas exceed the remaining token budget. Split the task or increase its budget before continuing.

Model notes:

    openminion: Drift found: `ToolDependencyDecl` should be `openminion.tools.ToolDependencyDecl` (or imported from `openminion.tools`). All other references verified: `openminion.modules.tool.runtime.plugins` exists as a module; `examples/sdk/application_runtime.py` and `API_COMPATIBILITY.md` are documentation references not requiring import validation.

## Run summary

- files_scanned: 1
- input_tokens: 113018
- output_tokens: 6050
- cache_read_tokens: 30688
- llm_calls: 16
- tool_calls: 24
- tool_errors: 0
- duration_ms: 177872
- files_reviewed: 1
