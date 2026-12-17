# Building blocks tested

Every claim here was observed while building this agent on `openminion==0.1.27`
(Python 3.11) inside GitHub Actions and against a loopback OpenAI-compatible
server that recorded the exact request bodies OpenMinion sends.

## What the agent uses

| Block | How it is used here | Evidence |
| --- | --- | --- |
| Agent execution | `openminion.Agent` as a bounded call: `with Agent(...) as agent: agent.run(prompt)` | `bounty_radar/agent.py` |
| Models | an `openai`-compatible profile pointed at another provider through `base_url` | `bounty_radar/config.py` |
| Tools | three `@tool(min_scope="READ_ONLY")` tools plus one write tool | `bounty_radar/tools.py` |
| Permissions / policy | the write tool is confirmed through `approval_callback`; read tools run unprompted | approvals list in `report.json` |
| Sessions | one `session_id` per run, and `run(..., resume=True)` to continue it | `agent.ask_in_session` |
| Structured output | `output_type=Shortlist` (pydantic) for the ranking | `agent.rank` |
| Deterministic pre-work | gates run before any model call | `bounty_radar/gates.py` |
| Diagnostics | `openminion status readiness`, run `stats` (llm calls, tokens) recorded in the report | `report.json` → `stats` |

## What worked

1. **Tool wiring is small and honest.** A decorated function becomes a model tool
   with its type hints as the args model; `forced_tools=["repo_health"]` proves the
   call path before a model is even involved.
2. **Scope classification behaves as documented.** `min_scope="READ_ONLY"` tools
   ran without a confirmation; the write tool (`write_shortlist`) produced an
   approval request that the callback received, and the callback's decision was
   honoured.
3. **Session continuity works across processes.** A later `Agent` with the same
   `session_id` and `resume=True` continues the earlier thread instead of starting
   a new one.
4. **`stats` are useful.** `llm_calls`, `input_tokens` and `output_tokens` come back
   on the result and go straight into the report, so a run can be costed.

## What broke or cost time

### 1. Reaching a provider other than the six built-in profiles is an override, not a feature

`openminion setup --list-providers --json` lists `openai`, `anthropic`,
`openrouter`, `ollama`, `cerebras`, `groq` and `cortensor-portal`. Gemini,
GitHub Models and any self-hosted gateway are reachable only by editing
`providers.openai.base_url` (and `api_key_env`) by hand:

```json
{"providers": {"openai": {"base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
                          "api_key_env": "GEMINI_API_KEY", "model": "gemini-3.5-flash-lite"}}}
```

Reproduce: `openminion setup --list-providers --json` (no gemini id), then run any
agent with a Gemini key — the only working path is the override above.

### 2. No way to bound how large a request gets

A loopback server recorded these bodies for one ranking turn on six candidates
(`bounty_radar/agent.py`, plain text mode, no structured output):

| request | purpose | characters |
| --- | --- | --- |
| 0 | routing/classification | 9,875 |
| 1 | the actual action turn | **22,422** |
| 2 | follow-up | 4,185 |
| 3 | follow-up | 4,737 |

The user prompt was 1,398 characters. The rest is OpenMinion's own scaffolding:
a 12,017-character task-context block plus 7,668 characters of tool schemas. For a
provider whose free tier caps a request at 16,000 characters, this fails with
`HTTP 413` before the model ever sees the candidate list, and there is no
configuration key that trims the scaffolding. A `context.max_request_chars` (or a
"lean mode" that drops task-context and tool-catalog text for small-context
providers) would make OpenMinion usable on free tiers.

Reproduce: point any agent at an OpenAI-compatible endpoint that enforces a small
request cap and log the body size.

### 3. Structured output grows the request further

`output_type=Shortlist` added a schema submission round; the measured bodies with
structured output were 15,417 / 27,964 / 6,951 / 7,503 characters. The largest is
1.8× the plain-mode action turn, which pushes more providers over their cap. The
validation failure is also reported as `AgentOutputValidationError` with the
*classifier's* JSON as `raw_text` on providers that answer the schema round with
prose, which reads as a schema bug rather than a provider capability gap.

### 4. A tool failure aborts the run instead of returning to the model

`repo_health` -> GitHub search returned `403` (search endpoint rate limit). The
exception travelled out of the tool and ended the whole run:

```
RuntimeError: GitHub request failed for /search/issues: HTTP Error 403: Forbidden
```

A tool that fails should hand the error back as a tool result so the model can
degrade ("merge history unknown") instead of killing the turn. This app works
around it with a search budget in `github_api._search_total` that returns `None`
and lets the gates treat the fact as unknown.

### 5. Memory tool schemas declare no parameters

`src/openminion/tools/memory/registrar.py` registers `memory.write`,
`memory.search` and `memory.forget` with `parameters={}`. The model therefore has
to guess the argument shape for tools whose arguments are non-trivial
(`memory.write` needs scope, type and key). The description carries the hint, but
a small model gets it wrong.

### 6. `config init` writes every provider

`openminion config init --provider echo` writes a 400-line `agents.json` with all
seven provider blocks, a channel policy, gateway settings and identity paths. A
minimal writer for a single application profile would make a repo-owned config
readable and diffable; this repo ships `python -m bounty_radar.config` for that
reason.

## Not OpenMinion, but it shaped this build

The GitHub connection used to build this repository is a GitHub App installation
without `workflows` permission, so a new workflow file cannot be pushed through
`git` or the contents API by the app. `radar.yml` was therefore written with a
personal access token that carries `workflow` scope. If you build on OpenMinion
inside an org with the same restriction, budget for that.
