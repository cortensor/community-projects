# Live run

Everything in this file is a command you can paste. The offline path needs no key and no
network; the live path needs a provider the SDK can reach.

`openminion setup --provider <p> --model <m> --no-chat` writes the OpenMinion config and
stops before the interactive chat. The supported setup presets are `openai`, `anthropic`,
`openrouter`, `ollama`, `cerebras`, `groq`, `cortensor-portal`, `xai`, `mistral`, `together`,
`custom-openai-compatible` and `custom-anthropic-compatible` `[VERIFIED: local environment,
output of openminion setup --list-providers]`.

## 1. Choose a provider

### A provider that speaks chat completions

```bash
export OPENAI_API_KEY=...            # or ANTHROPIC_API_KEY, or OPENROUTER_API_KEY
openminion setup --provider openai --model gpt-4o-mini --no-chat
```

`openminion setup` never asks for the key on the command line: the SDK reads it from the
environment or from the config file `[VERIFIED: local file
openminion/modules/llm/providers/factory.py]`.
Keep the key in the environment or in `~/.openminion/agents.json`. Never in this repository.

### A local provider

No credential and no cost. The `ollama` preset needs no key `[VERIFIED: local environment,
output of openminion setup --list-providers]`.

```bash
ollama pull qwen2.5:3b
openminion setup --provider ollama --model qwen2.5:3b --no-chat
```

### A provider that only speaks the Responses API

Every provider adapter in the SDK posts to a chat completions endpoint, so a gateway that
only serves `/v1/responses` cannot be used directly
`[VERIFIED: local file
openminion/modules/llm/providers/openai/adapter.py]`.
This project ships a small protocol bridge for that case. It is a transport, not an agent:
the SDK still runs the agent, the tool loop and the policy layer, the bridge only translates
the request and the response.

```bash
export OPENAI_API_KEY=...                     # the gateway key, read from the environment
uv run openminion-triage bridge --port 8765 \
  --upstream https://agentrouter.org/v1 \
  --debug-log /tmp/openminion-bridge.jsonl
```

The bridge listens on `http://127.0.0.1:8765/v1/chat/completions`, forwards the request to
`{upstream}/responses`, and converts the answer back into a chat completion. It forwards the
`Authorization` header it receives and never reads, stores or logs a key. The `originator`
header the gateway expects is added by the bridge, and every request and response is written
to the debug log when `--debug-log` is given.

Point the OpenMinion config at the bridge:

```bash
uv run python - <<'PY'
from openminion_triage.agent import write_provider_config

write_provider_config(
    ".openminion/agents-agentrouter.json",
    "openai",
    "gpt-6.2-sol",
    api_key_env="OPENAI_API_KEY",
    base_url="http://127.0.0.1:8765/v1",
    extra={"timeout_seconds": 300},
)
PY
```

The config holds no key, only the name of the environment variable that carries it.

## 2. Check the provider before the workflow

```bash
uv run openminion-triage doctor --config ~/.openminion/agents.json --check-turn
```

The command shells out to `openminion doctor --json` and passes the exit code back
`[VERIFIED: local file src/openminion_triage/cli.py]`.

## 3. Run the triage

```bash
uv run openminion-triage run --issue ISS-101 --live --config ~/.openminion/agents.json
```

One command, three outputs:

1. the structured decision on the terminal,
2. the run receipt at `reports/runs/ISS-101-<UTC timestamp>.json`,
3. a non-zero exit code if the turn failed.

Add `--force-tools` to pin the first tool call to `read_issue`, `--timeout <seconds>` to
change the turn budget, and `--json` to print the raw run payload instead of the report.

### Expected output shape

```text
issue ISS-101
  mode     live
  provider openai / gpt-4o-mini
  session   0f9c...
  run id    3fb...
  state     completed
  tools     ['read_issue', 'list_issues', 'issue_stats']
  stats     {'input_tokens': 812, 'output_tokens': 96, 'llm_calls': 2, 'tool_calls': 1, ...}
## ISS-101 — high

- category: bug
- summary: Crash on startup when the config file is missing
- next action: open a bug fix against the config loader
- confidence: 0.86
- evidence:
  - The process aborts with an unhandled FileNotFoundError
  evidence
    - [verbatim] read_issue: The process aborts with an unhandled FileNotFoundError
  receipt   reports/runs/ISS-101-20261127T120000Z.json
```

The `evidence` block is the explainability part: every claim in the decision is matched back
to the tool call that produced the fact, with the match strength `verbatim`, `partial` or
`named`. A claim that cannot be traced is printed as `unlinked`, never silently dropped.

### What the recorded live run looks like

The live run of this project, against `gpt-6.2-sol` behind the bridge
`[VERIFIED: local file reports/runs/ISS-101-20261129T163407Z.json]`:

```text
issue ISS-101
  mode     live
  provider openai / gpt-6.2-sol
  session   d1030213cba846f2bff3ae3c522b6cc9
  run id    169eae1536044d8f810f441222d250ca
  state     completed
  tools     ['read_issue', 'list_issues', 'issue_stats']
  stats     {'input_tokens': 13113, 'output_tokens': 3967, 'cache_read_tokens': 0,
             'llm_calls': 4, 'tool_calls': 1, 'tool_errors': 0, 'duration_ms': 50544}
## ISS-101 — high

- category: startup bug
- summary: The Python application cannot start without a config file because an unhandled
  FileNotFoundError aborts the process.
- next action: Handle FileNotFoundError when loading the config by creating a default config,
  and add a regression test that verifies startup succeeds when the file is absent.
- confidence: 0.98
- evidence:
  - ISS-101 reports that the process aborts instead of creating a default config.
  - The tracker records a 100% reproduction rate and 12 user reports.
  - Tracker labels: bug, startup, python.
  evidence
    - [partial] read_issue: The Python application cannot start without a config file ...
    - [none] unlinked: The tracker records a 100% reproduction rate and 12 user reports.
  receipt   reports/runs/ISS-101-20261129T163407Z.json
```

### Expected receipt shape

```json
{
  "receipt_version": 1,
  "generated_at": "2026-11-27T12:00:00+00:00",
  "command": "openminion-triage run --issue ISS-101 --live --config ~/.openminion/agents.json",
  "mode": "live",
  "provider": "openai",
  "model": "gpt-4o-mini",
  "issue": {"id": "ISS-101", "title": "...", "labels": ["bug"], "...": "..."},
  "decision": {"issue_id": "ISS-101", "severity": "high", "...": "..."},
  "claims": ["Crash on startup when the config file is missing", "..."],
  "evidence_links": [
    {"claim": "...", "tool": "read_issue", "arguments": {"issue_id": "ISS-101"},
     "match": "verbatim", "facts": {"id": "ISS-101", "body": "..."}}
  ],
  "tool_observations": [
    {"sequence": 1, "tool": "read_issue", "arguments": {"issue_id": "ISS-101"},
     "facts": {"id": "ISS-101", "title": "...", "body": "...", "labels": ["bug"]},
     "result_excerpt": "..."}
  ],
  "sdk": {
    "session_id": "0f9c...",
    "run_id": "3fb...",
    "run_state": "completed",
    "stats": {"input_tokens": 812, "output_tokens": 96, "llm_calls": 2, "tool_calls": 1},
    "metadata": {"provider": "openai", "tool_calls_count": "1", "...": "..."}
  },
  "error": null,
  "error_kind": null,
  "error_class": null
}
```

Print it back as markdown with:

```bash
uv run openminion-triage receipt --in reports/runs/ISS-101-20261127T120000Z.json
```

## 4. Run the full probe list against the live provider

```bash
uv run openminion-triage probe --live --config ~/.openminion/agents.json \
  --out reports/diagnostics-live.json
```

The live probe list is the same list as the offline one. What changes is the status of the
probes that need a provider that talks back:

| Probe | Offline | Live |
|-------|---------|------|
| `output_type_validation` | failed, the echo provider cannot emit the schema | exercised, if the provider honours the schema |
| `agent_output_validation_error` | exercised | skipped, because the reply validated |
| `tool_execution` | skipped, the echo provider never requests a tool | exercised, if the provider requests a tool |

The error probes (`provider_error_path`, `turn_timeout_path`), the subagent probe, the session
probe and the tool policy probes behave the same in both modes: they use their own
configuration and do not depend on the live provider.

A failure stays a failure. If the live provider answers without calling a tool, the
`tool_execution` probe is recorded as skipped with the reason, not as a pass.

The recorded live list of this project is 18 probes, 16 exercised, 0 failed, 2 skipped, 6
agent runs `[VERIFIED: local file reports/diagnostics-live.json]`.

## 5. What to put on screen

For a demo, four commands and one file are enough:

1. `uv run openminion-triage list-issues` — the corpus.
2. `uv run openminion-triage run --issue ISS-101 --live --config ~/.openminion/agents.json`
   — the decision and the receipt path.
3. `uv run openminion-triage receipt --in reports/runs/<the file just written>` — the same
   run as markdown, with the claim to tool table.
4. `uv run openminion-triage report --in reports/diagnostics-live.json` — the probe table,
   with the statuses that were really recorded.

The screen should show the tool that produced each fact, because that is the part a judge
cannot get from the SDK's documentation.

## Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| `live mode needs an OpenMinion config file` | no config was written yet | run `openminion setup --provider <p> --model <m> --no-chat` |
| `ProviderError: ... API key is missing` | the SDK did not find the key | export the key the preset names, or set `providers.<name>.api_key_env` |
| `TurnTimeoutError` | the turn outran its budget | raise `--timeout` and the provider timeout in the config |
| `UnknownProfileError: Unknown agent profile 'triage'` | the config catalog has no `triage` agent | the config was written by another tool, not by this project |
| the decision is empty and the error is `output_validation` | the provider answered with prose instead of the schema | ask for the JSON object in the agent instructions, or add `--plain` |
| `401 unauthorized_client_error` from the gateway | the gateway only serves known clients | run the bridge, it adds the `originator` header |
| `400 ... does not support /v1/chat/completions` from the gateway | the gateway only serves the Responses API | run the bridge, it translates the request |
| `500 ... tool_choice of type string` from the gateway | the gateway does not accept an object `tool_choice` | the bridge maps a named tool choice to `required` |
| the turn answers `I could not safely update the task conditions` | the model put a `question_quote` in the task sidecar | the bridge drops that field, see rough edge 8 in `docs/BUILDING-BLOCKS.md` |
