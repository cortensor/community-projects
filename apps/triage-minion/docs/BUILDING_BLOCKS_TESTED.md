# Building Blocks Tested — OpenMinion 0.1.26

Environment: Python 3.12.16, Linux x86_64, 4 vCPU, no GPU, no provider API key
(`provider: echo`, the credential-free path from `openminion config init --provider echo`).
Every row below was run in this environment on 2026-12-14; the command or probe that
produced it is named so it can be repeated.

## What we used, and whether it worked

| Building block | How we used it | Result |
|---|---|---|
| Tool declaration (`@tool`) | 6 tools with `min_scope="READ_ONLY"`, `idempotent=True`, or `dangerous=True` | Works. `ToolDecl` carries `name, description, min_scope, dangerous, idempotent, tags, capabilities, aliases, confirmation_preview, policy_authorizer` |
| Tool call as plain function | `list_tickets(3)`, `classify_ticket("T-1002")` inside the pipeline | Works. The handler is the decorated function itself; the metadata lives on `tool_decl` |
| `Agent(instructions, tools, session_id)` | digest turn over the finished triage | Works. Bootstraps the runtime from `.openminion/agents.json` |
| `agent.run(msg, approval_callback=...)` | gate on `queue_reply` (`dangerous=True`) | Signature accepted; **not invoked under echo** (see finding 1) |
| `AgentRunResult` | reading `text`, `session_id`, `thread_id`, `run_state`, `stats` | Works. Fields: `id, text, output, raw, run_id, run_state, session_id, thread_id, stats, metadata` |
| Session continuity / `resume=True` | second turn on the same `session_id` | Works. `thread_id` came back as `probe-read:dd9c10b87cec491d8cf1c02846ceef16` |
| Runtime config bootstrap | `OpenMinionConfig` + `save_config` when `.openminion/agents.json` is absent | Works, but the failure without it is abrupt (finding 4) |
| Provider list | reading the generated config | 8 providers ship by default: `openai, anthropic, openrouter, groq, cerebras, ollama, cortensor, echo`. The built-in `cortensor` provider targets `http://127.0.0.1:8080/api/v2/completions`, model `gpt-oss-20b`, `privacy_level: high` |
| `stats` | per-turn telemetry | `{'input_tokens': 0, 'output_tokens': 0, 'cache_read_tokens': 0, 'llm_calls': 4, 'tool_calls': 0, 'tool_errors': 0, 'duration_ms': 297}` for one echo turn |
| Typed errors | `ProviderError` with `.code` / `.message` | Works |
| `openminion tools list / schema / run` | explored for policy dry-runs | CLI can execute a tool call; in-process decorated tools are not visible to it (finding 3) |

## What did not work as expected

### 1. `forced_tools` is silently ignored on the echo provider

```python
@tool(dangerous=True)
def send_it(text: str) -> str: ...

with Agent(tools=[send_it], session_id="probe-nocb", forced_tools=["send_it"]) as a:
    r = a.run("send hello")          # no approval_callback at all
# r.text == "openminion: send hello", r.run_state == "completed", stats.tool_calls == 0
```

The tool was never called and nothing said so. The same happens with a callback that
returns `False`: the callback is never reached (`callback calls: []`). For a runtime whose
selling point is an auditable action policy, "the dangerous tool you forced was skipped
and the turn still reports completed" is the failure mode a harness cannot see.

### 2. `llm_calls` counts 4 for a single echo turn

One `agent.run()` on echo reported `llm_calls: 4`. If that counter is used for cost or
retry dashboards it overstates provider round-trips fourfold on this path.

### 3. The action policy cannot be exercised without a model provider

`READ_ONLY` / `WRITE_SAFE` / `dangerous` are classified correctly at declaration time, but
the classification only takes effect inside the runtime's own tool-invocation path. Calling
the decorated function from our pipeline bypasses it; `openminion tools run` does not see
in-process tools. With no provider key there is no path that both runs our tools and
applies the policy, so we test the gate with our own `approval_callback` and a unit test on
the declaration instead.

A "policy dry-run" — `openminion tools classify <decl>` or a `dry_run=True` argument on
`agent.run` that walks the tool plan through the policy without a provider — would make
approval gates CI-testable offline. That is the single change that would have helped us
most.

### 4. Missing config fails late and without a hint

```
openminion.base.config.manager.ConfigManagerError: config file not found:
.../.openminion/agents.json
```

Raised from deep inside `_ensure_runtime()` on the first `agent.run()`, with no pointer to
`openminion config init --provider echo`. We made `bootstrap.py` create the file, which is
three lines of config API — worth doing in the runtime.

### 5. `approval_callback` is only on `run()`, not on `Agent()`

`Agent.__init__` has `instructions, output_type, runtime, config_path, agent_id, model,
tools, forced_tools, handoffs, name, session_id, subagent_context,
delegated_memory_request` — no approval callback. A gate that lives only in the call site
is easy to forget on one code path; a constructor-level default (`approval_callback=None`
means deny) would fail closed instead of open.

### 6. No way to ask "would this call be allowed?"

`ToolDecl.min_scope` tells you what the tool is, not what the policy will do with it for
this agent, session and config. Pre-flighting a plan before executing it needs a public
helper.

## What worked well

- `openminion config init --provider echo` gave us a runtime in one command with no key,
  which is why the whole project is CI-runnable offline.
- Config and storage paths are per-project (`.openminion/`), so the test suite does not
  touch a global home directory.
- Session resume is a single flag, and `thread_id` is stable and readable.
- Error strings from tools pass through unchanged, so a tool can fail with a typed message
  (`ERROR: no ticket T-9`) without the agent turning it into prose.
- The bundled `cortensor` provider means a Portal user only has to fill `api_key` and pick
  a model; nothing in our code changes.
