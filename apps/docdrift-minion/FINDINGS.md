# Findings

Log of SDK behaviour I observed while building docdrift. Each entry has a repro.

Environment for every entry: `openminion==0.1.25` from PyPI, Python 3.12.13,
macOS 26.5.2 arm64, installed with `uv add openminion==0.1.25` into a fresh
project. Provider: `echo` unless an entry names another.

## 2026-12-03

### 1. `sessctl` crashes on a base install

```
$ uv run sessctl --help
  File ".../openminion/modules/session/cli.py", line 32, in <module>
    from openminion.tools.blockchain.preparations import purge_blockchain_session_records
  ...
  File ".../openminion/tools/blockchain/resolution.py", line 10, in <module>
    from web3 import Web3
ModuleNotFoundError: No module named 'web3'
$ echo $?
1
```

Expected: help text, as the other 22 console scripts print.
Actual: traceback before argument parsing. `web3` ships only with the
`blockchain` extra, and `session/cli.py` imports the blockchain tools at module
level. `python -c "import openminion.modules.session.cli"` fails the same way.

Upstream: already reported as #966.

### 2. `--help` exits 0 after an unknown word on a leaf command

```
$ uv run openminion nosuchcmd --help; echo $?        # 2, "invalid choice"
$ uv run openminion config nosuch --help; echo $?    # 2, "invalid choice"
$ uv run openminion setup nosuchsub --help; echo $?  # 0, prints `setup` help
```

Expected: exit 2 for all three.
Actual: argparse prints help as soon as it reaches `--help`, so a leaf command
that takes no positionals accepts any word before it. This is argparse
behaviour. It matters to anyone who checks commands by exit code:
`check_cli` compares the help text of each level with its parent and treats
unchanged help as "not a subcommand".

### 3. `openminion --help` omits a subcommand that exists

```
$ uv run openminion --help | grep -c agent-ctl      # 0
$ uv run openminion agent-ctl --help; echo $?       # 0, lists ls/status/spawn/...
$ uv run openminion nosuchcmd 2>&1 | grep -o "agent-check, agent-ctl, message"
agent-check, agent-ctl, message
```

Expected: the help listing and the "choose from" list agree.
Actual: the error message names `agent-ctl`; the help listing does not.

### 4. Four console scripts print a different name in their usage line

```
$ for s in ctxctl skillctl openminiond runtimectl; do uv run $s --help | head -1; done
usage: contextctl [-h] {build} ...
usage: skill [-h] [--home-root HOME_ROOT] [--data-root DATA_ROOT]
usage: openminion.daemon [-h] {serve} ...
usage: python -m openminion.services.runtime [-h] COMMAND ...
```

Expected: the usage line shows the command I typed.
Actual: two aliases show their sibling's name, and two show a module path.

### 5. `setup` and `config init` use different provider ids, and only one has `echo`

```
$ uv run openminion setup --list-providers | grep -c "^echo"   # 0 of 20 presets
$ uv run openminion config init --help | grep -o "{echo[^}]*}"
{echo,openai,anthropic,claude,openrouter,cerebras,groq,ollama,cortensor}
```

Expected: `openminion setup --provider echo` works (our plan assumed it).
Actual: `echo` exists only under `config init`. The README documents this
path, so the docs are right and our plan was wrong. The two id lists also
differ elsewhere: `setup` has `cortensor-portal` and `cortensor-router`,
`config init` has `cortensor` and `claude`.

### 6. `output_type` accepts the first JSON object found anywhere in the reply

```python
from pydantic import BaseModel
from openminion import Agent, AgentOutputValidationError

class Report(BaseModel):
    findings: list[str]

with Agent(output_type=Report, config_path=".openminion/agents.json") as agent:
    agent.run('then {"findings": []} and {}').output   # Report(findings=[])
    agent.run('note {} then {"findings": []}')         # AgentOutputValidationError
```

The echo provider replies `openminion: <message>`, so the message is the reply.

Expected: both replies treated alike.
Actual: `Agent._coerce_output` falls back to the first decodable `{...}` in
the text and tries no other. A valid object after a stray `{}` fails. A prompt
that shows an example object "passes" on echo: the docdrift smoke run reported
`0 claims, 0 unparsed chunks` because echo sent back the `{"findings": []}`
example from my own prompt.

Upstream: PR #738 changes this to scan every balanced object.

### 7. A failed validation discards the run's stats

```python
try:
    Agent(output_type=Report, config_path=".openminion/agents.json").run("hello")
except AgentOutputValidationError as exc:
    print(sorted(vars(exc)))   # ['raw_text', 'validation_error']
```

Expected: `stats`, `run_id` and `session_id` of the turn that ran.
Actual: the exception carries the raw text and the pydantic error. The turn
completed and cost tokens, and the caller cannot count them. docdrift's run
summary therefore undercounts by every unparsed chunk.

Upstream: filed as #990. The maintainers confirmed it, and the fix is open as
openminion/openminion#1001.

### 8. One `Agent.run()` reports three or four LLM calls

```python
with Agent(config_path=".openminion/agents.json") as agent:
    r = agent.run("hello")
print(r.stats["llm_calls"], r.metadata["llm_call_counts_by_purpose"])
# 3 {"act": 0, "decide": 0, "entry": 1, "follow_up": 0, "freshness_classify": 2, ...}
```

Expected: 1.
Actual: 3 for a plain agent (`entry` 1, `freshness_classify` 2). With
`output_type=` set I saw 4. Token counts are 0 on echo, so I have not measured
the cost on a real provider yet.

Upstream: already reported as #777 and #635.

### 9. `forced_tools` does not run a tool on the echo provider

```python
with Agent(config_path=".openminion/agents.json",
           tools=[write_patch], forced_tools=["write_patch"]) as agent:
    r = agent.run("check openminion.Agent", approval_callback=callback)
print(r.stats["tool_calls"], r.metadata["tool_loop_termination_reason"])
# 0 model_final
```

Expected: the runtime calls the forced tool, and the callback fires for
`write_patch`.
Actual: no tool call and no callback. I cannot exercise the approval gate
without a tool-calling model. The policy classification is checkable offline:
`derive_tool_risk_spec` returns `default_confirm=True` for bare `@tool` and
`False` for `@tool(min_scope="READ_ONLY", idempotent=True)`.

Upstream: #724 reports the same for Ollama.

### 10. One echo turn creates 20 files

```
$ uv run openminion --home-root "$PWD" config init --provider echo   # 1 file
$ uv run python docdrift.py --docs fixtures --config .openminion/agents.json --limit 1
$ find .openminion -type f | wc -l    # 20
$ du -sh .openminion                  # 2.1M
```

Expected: a config and a session store.
Actual: 17 SQLite databases (memory, identity, skills, policy, telemetry,
ops, task, artifact, retrieve, brain, authored tools) plus two `.bak` copies.
All of them land beside the config file. Nothing appeared under `~`, which I
checked by repeating the run with `HOME` pointed at an empty directory.

### 11. Three Typer scripts print a traceback for an unknown subcommand

```
$ uv run brainctl zzznosuch --help; echo $?
╭───────────────────── Traceback (most recent call last) ──────────────────────╮
│ .../.venv/bin/brainctl:12 in <module>                                        │
...
UsageError: No such command 'zzznosuch'.
1
$ uv run memctl zzznosuch --help; echo $?
Usage: memctl [OPTIONS] COMMAND [ARGS]...
│ No such command 'zzznosuch'.                                                 │
2
```

Expected: a usage error and exit 2 from every script.
Actual: `brainctl`, `agentregctl` and `openminion-tool` print a Python
traceback and exit 1. `memctl`, `opsctl` and `identityctl` print the clean
error and exit 2.

### 12. A denied approval ends the turn with a fixed reply

Setup: `EchoProvider.complete` swapped for a scripted stand-in that calls
`check_import`, then `write_patch`; the approval callback returns `False`.

```python
result = agent.run(message, approval_callback=lambda *a: False)
print(result.text)    # openminion: Confirmation denied. The action was not run.
print(result.stats)   # {'llm_calls': 5, 'tool_calls': 1, ...}
```

Expected: the model sees the denial and writes its own final answer.
Actual: the turn stops with that sentence as `result.text`. The earlier
`check_import` call ran and its ledger entry survives. No patch file exists.
I saw this with the scripted provider only.

This is why docdrift dropped `output_type`. With a Pydantic output model the
fixed sentence fails validation (upstream #883), the turn raises
`AgentOutputValidationError`, and every finding from that chunk is lost along
with its stats (entry 7). docdrift now records each tool call in its own
ledger and builds the report from that.

### 13. A provider failure surfaces as `ProviderError` with a wrapped message

Setup: the same stand-in, raising `ProviderError("scripted outage")`.

```python
agent.run(message)
# ProviderError: PROVIDER_ERROR: The configured model provider failed before it
# could return a decision (ProviderError: scripted outage). Please retry or
# switch models.
```

Expected and actual agree: `openminion.ProviderError` reaches the caller, and
the next `agent.run()` on the same `Agent` works. docdrift records the chunk as
failed and continues.

### 14. Importing an alembic `env` module raises

```
$ uv run python -c "import openminion.modules.memory.storage.migrations.env"
AttributeError: ...
```

Expected for an alembic `env.py`. It matters to any tool that imports package
modules by name: docdrift reports UNKNOWN for a module that raises on import.

### 15. `--help` costs about 0.6 s per call

```
$ time uv run openminion setup --help >/dev/null    # 0.59 s total
```

A scan of 105 files (237 checks) takes about 3 minutes, nearly all of it CLI
start-up. docdrift caches help text per subcommand path within a run.

### 16. `--help` also exits 0 after an undeclared flag

```
$ uv run openminion config diff --force --help; echo $?   # 0, prints `config diff` help
$ uv run openminion config diff --force; echo $?
openminion: error: unrecognized arguments: --force
2
$ uv run openminion config diff --help | grep -- --force
  --replace   Compare as `config import --force` would (replace instead of merge)
```

Expected: a flag the command rejects fails with `--help` too.
Actual: argparse prints help and exits 0, and the help text mentions `--force`
in another option's description. A checker that greps help for the flag name
passes it. docdrift now counts a flag only in the usage synopsis or at the
start of an option row.

## 2026-12-04: first runs on real models

Providers: Groq free plan (`openai/gpt-oss-120b`) and OpenRouter
(`nvidia/nemotron-3-ultra-550b-a55b:free`). I counted requests by wrapping
`httpx.Client.send`.

### 17. A plain `Agent` sends about 9,200 tokens to say hello

```python
with Agent(config_path=".openminion/agents.json", instructions="Reply with one word.") as agent:
    agent.run("hello")
# request: 45,209 bytes, 4 messages (19,119 chars), 8 tools (26,002 chars of schema)
# tools: tool.request, respond, coding, plan, research, decompose, clarify, review.diff
# Groq: HTTP 413, "tokens per minute (TPM): Limit 8000, Requested 9212"
```

Expected: a one-word exchange fits a small plan.
Actual: the default tool set costs 26,000 characters of schema per request.
Groq's free plan caps a request at 8,000 tokens, so
`openminion doctor --check-turn` fails there with `agent.turn_smoke`.
OpenMinion sent the same oversized request at least five times before it
raised `ProviderError`.

Passing `tools=[...]` replaces the default set. The same message with
docdrift's three tools is 16,559 bytes and 4,004 input tokens, and Groq
answers it.

### 18. A tool loop does not fit 8,000 tokens per minute

```
$ uv run python docdrift.py --docs fixtures --config .openminion/agents.json
part 1 failed: ProviderError: RATE_LIMITED: ... tokens per minute (TPM): Limit...
```

The model made two real tool calls, then the third request of the turn hit
Groq's per-minute cap. `ProviderError` reached docdrift, which marked the
chunk failed and exited 2 with the report's first line saying `INCOMPLETE`.
Each request in a turn resends about 4,000 tokens, so two requests fill the
minute.

### 19. The default turn timeout is 90 seconds

```
part 1 failed: TurnTimeoutError: Turn execution timed out after 90.00 seconds.
```

On the OpenRouter free model the fixture turn made 12 requests in 90 seconds
and had not finished. `agent.run(..., timeout_seconds=300)` let the same turn
complete. docdrift now passes 300.

### 20. The approval gate works on a real model

```python
agent.run(MSG, timeout_seconds=300, approval_callback=lambda *a: False)
# callback asked: [('write_patch', ['content', 'file'])]
# text: openminion: Confirmation denied. The action was not run.
# stats: llm_calls 4, tool_calls 1    patches/: does not exist

agent.run(MSG, timeout_seconds=300, approval_callback=lambda *a: True)
# stats: llm_calls 9, tool_calls 2    patches/fixtures%2Fdrifted.md.patch written
```

`MSG` asks the model to check `openminion.api.TurnWidget` and save a
correction with `write_patch`. The callback fired once per run, for
`write_patch` only. `check_import` ran without asking. A denial wrote nothing
and ended the turn with the fixed sentence from entry 12, so that entry now
holds on a real model too.

I repeated this the same day through docdrift's own terminal prompt, on
`claude-sonnet-5` with the `anthropic` provider:

```
$ uv run python docdrift.py --docs fixtures --config .openminion/agents.json; ls patches
write_patch asks to run with:
{'file': 'fixtures/drifted.md', 'content': '# Quickstart (seeded fixture)...'}
approve? [y/N] n
wrote DRIFT_REPORT.md
ls: patches: No such file or directory
```

Answering `y` on a second run wrote `patches/fixtures%2Fdrifted.md.patch`.
That run prompted twice. The model's first `write_patch` call had no
`content` argument, and OpenMinion asked me to approve it before it checked
the arguments. I approved, the call failed (`tool_errors: 1`), the model
retried with both arguments, and OpenMinion asked again.

### 21. A token-budget stop comes back as a normal reply

Part 1 of `docs/building-agentic-applications.md` (8,000 characters) returned:

```
openminion: The task, messages and tool schemas exceed the remaining token
budget. Split the task or increase its budget before continuing.
```

Expected: an exception, or a field that marks the turn as cut short.
Actual: `agent.run()` returned this sentence as `result.text` and raised
nothing. docdrift counted the chunk as reviewed. The tool calls made before
the stop are in the ledger. I have not checked `result.metadata` for a
marker yet. Upstream: #770 reports the same shape for the time budget.

### 22. What a turn costs on a real model

| Turn | LLM calls | Tool calls | Input tokens | Time |
|---|---|---|---|---|
| Fixture, one chunk | 5 | 8 | 18,877 | 43 s |
| Approved `write_patch` | 9 | 2 | not recorded | not recorded |
| `building-agentic-applications.md`, two chunks | 16 | 24 | 113,018 (30,688 cached) | 178 s |

OpenRouter's free models allow 50 requests a day without paid credits. That
covers about three doc pages.

### 23. The model invents the names it checks

On `docs/building-agentic-applications.md` the model made 24 checks. 22 came
back OK and 2 came back MISSING:

- `check_signature(openminion.Agent.run, ['prompt', 'timeout_seconds'])`. The
  page calls `agent.run(prompt, timeout_seconds=120)`. `prompt` is a
  positional variable and the model passed it as a keyword name.
- `check_import(openminion.ToolDependencyDecl)`. The page names
  `ToolDependencyDecl` in prose with no module. The model guessed the
  top-level package, then found the class in `openminion.tools`.

The page is correct in both places. A tool can verify a name, and it cannot
verify that the page claimed that name. docdrift now lists model findings in
their own report section for a person to review, and only scan findings set
exit status 1.

## What the gate found

- `v0.1.25` (README, `docs/`, `examples/`; 105 files): 237 checks (54 imports,
  183 commands), 0 missing. The report is identical with `FORCE_COLOR=1
  TERMINAL_WIDTH=40` set. Report: `reports/current.md`.
- `v0.0.2` docs against the 0.1.25 package (55 files): 27 checks, 6 missing.
  `openminion dashboard` is gone, and so are `openminion.extensions.base`
  (`Plugin`, `PluginContext`) and `openminion.providers.base` (`LLMProvider`,
  `ProviderRequest`, `ProviderResponse`). Report: `reports/v0.0.2.md`.
- The public docs site (103 pages, 61 imports, 441 command lines, 231 flags),
  checked with a one-off script that used the same checkers: 0 missing. The
  docs match the package at the level these checks reach.

## Confirmed as documented

- `Agent(...)` is keyword-only. `Agent.run(message, *, session_id, thread_id,
  timeout_seconds, approval_callback, cancel_event)` is synchronous.
- `@tool` returns the original function with `tool_decl`, `tool_family_spec`
  and `tool_args_model` attached, so tests can call tools as plain functions.
- `AgentOutputValidationError` and `AgentRunResult` import from `openminion`.
- `result.stats` keys: `input_tokens`, `output_tokens`, `cache_read_tokens`,
  `llm_calls`, `tool_calls`, `tool_errors`, `duration_ms`.
- 30 claims picked by hand from `README.md`, `docs/getting-started.md` and
  `docs/building-agentic-applications.md` at tag `v0.1.25` (commit `19ec40c`)
  all pass `check_import`, `check_signature` and `check_cli`.

## Not measured yet

Issues #853, #811, #804, #790 and #852. docdrift avoids #853 by not using
`output_type`, and works around #811, #804 and #790 with short instructions,
chunks under 8,000 characters and short tool results. I have not measured any
of them on 0.1.25: the free quota ran out after the runs above.
