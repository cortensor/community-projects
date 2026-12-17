# Upstream findings

Found while building Cortensor Starter on OpenMinion 0.1.26 (PyPI), Dec 14 2026. Each one has a
script in `repros/` that prints the evidence and exits 0 when the problem reproduces. Before
drafting, we searched openminion/openminion issues and PRs for each one (queries listed at the end).
Re-checked on OpenMinion 0.1.27 (PyPI) on Dec 17 2026: all nine offline repros still reproduce,
and so does finding 4.

Filed on openminion/openminion on Dec 17 2026: findings 1 to 4 as
[#1253](https://github.com/openminion/openminion/issues/1253),
[#1254](https://github.com/openminion/openminion/issues/1254),
[#1255](https://github.com/openminion/openminion/issues/1255) and
[#1256](https://github.com/openminion/openminion/issues/1256), and the OpenMinion side of finding 11
as [#1257](https://github.com/openminion/openminion/issues/1257). Our evidence for findings 6, 8
and 9 is on [#724](https://github.com/openminion/openminion/issues/724#issuecomment-7808010031),
[#1087](https://github.com/openminion/openminion/issues/1087#issuecomment-7808019727) and
[#725](https://github.com/openminion/openminion/issues/725#issuecomment-7808028963).

| # | Finding | Area | Status upstream | Repro |
|---|---|---|---|---|
| 1 | The Cortensor provider's v1-to-v2 URL rewrite makes the router's trial and x402 completion routes unreachable | providers (cortensor) | new, filed as [#1253](https://github.com/openminion/openminion/issues/1253) | `repro_1_trial_route_rewrite.py` |
| 2 | A key-less default agent stops `APIRuntime` from starting, even for runs on other agents | runtime, setup | new, filed as [#1254](https://github.com/openminion/openminion/issues/1254) | `repro_2_keyless_default_agent.py` |
| 3 | An unknown `runtime.process_mode` silently runs as daemon (`in_process` included) | config | new, filed as [#1255](https://github.com/openminion/openminion/issues/1255) | `repro_5_process_mode_fallback.py` |
| 4 | `setup --json` is documented as general but only works with `--list-providers` | cli | new, filed as [#1256](https://github.com/openminion/openminion/issues/1256) | command below |
| 5 | `output_type` validation failure drops the run's stats and ids | sdk | known: #990, #1123 (fix PR #1001) | `repro_3_output_type_drops_stats.py` |
| 6 | `forced_tools` is not enforced on Ollama | sdk, providers | known: #724, #909; our numbers [added to #724](https://github.com/openminion/openminion/issues/724#issuecomment-7808010031) | `starter explain` receipts |
| 7 | Freshness refusal text is malformed ("answer.. Please", "because Missing", internal domain name) | brain | related to #726, #809, #835 | `repro_4_freshness_message.py` |
| 8 | A JSON final answer voids the closure verdict on every provider except Portal; the same decoding reaches ordinary `str` tool arguments | providers (bridge), brain | known: #1087, #1050; our numbers and the Portal exception [added to #1087](https://github.com/openminion/openminion/issues/1087#issuecomment-7808019727) | `repro_6_json_final_answer.py`, `repro_9_tool_string_arg_decoded.py` |
| 9 | Ollama gets no `num_ctx`, and the server's 4,096-token default cuts the start of OpenMinion's act calls | providers (ollama) | known: #725 (fix PR #737 open); our server-side measurement [added to #725](https://github.com/openminion/openminion/issues/725#issuecomment-7808028963) | `repro_7_ollama_no_num_ctx.py` |
| 10 | Each string in a tool result reaches the model cut at 1,200 characters | brain (tool messages) | known: #790 (awaiting release); our consequence below | `repro_8_tool_result_cut.py` |
| 11 | Portal answers OpenMinion's forced `submit_output` call with HTTP 502 when the model's arguments miss the schema, so on `oss-20b` the closure judge voids every tool turn; `gemma4` passes | Portal gateway; brain (closure, structured retry) | new; the OpenMinion side filed as [#1257](https://github.com/openminion/openminion/issues/1257), Portal's side for Cortensor | `repro_10_portal_structured_502.py` (needs a key: `make repro-portal`) |

Cortensor side (for the Cortensor Discord, not the OpenMinion tracker): on Dec 14 at about
12:40 UTC, one keyless `POST /api/v1/trial/completions` to router1-m1 (session 133, one-word
prompt, max_tokens 64) ended in nginx `504 Gateway Time-out` after 301.0 s, and the router's
`/api/v1/about` reported `processed_since_start: 0`.

Also Cortensor side: the Discord link on the Hackathon #5 docs page and the DoraHacks page,
`discord.gg/cortensor`, is dead. On Dec 14 at 15:59 UTC Discord's public invite API
(`/api/v10/invites/cortensor`) answered 404 `Unknown Invite` (code 10006), and the server's
`vanity_url_code` is unset. The invite on cortensor.network, `discord.gg/gPHh6wtZyK`, works:
the "Cortensor Network" server, created by the `cortensor` account, no expiry. The hackathon
page sends entrants to Discord for Portal and Gemma 4 access, so this link is the way in.

Also Cortensor side: the hackathon page lists "Portal and Gemma4 access coordination: TBD",
but Portal keys are self-serve: sign up at portal.cortensor.network and create a free key
(a team member pointed us there on Dec 15). The page does not link the Portal. The Portal
app's built-in model list (Dec 15) marks only `oss-20b` "Available now"; `gemma4` (Gemma 4
E4B), `oss-120b` and `qwen` say "No active capacity". Measured the same day with one tiny
request each (07:37 UTC): `gemma4` answered in 11.7 s, so that label is stale; `oss-120b` got
502 `router_error` in 2.2 s and `qwen` 504 `router_timeout` after 437.8 s; `oss-20b` returned
200 with empty content after spending its 16-token cap (it reasons before answering).

Also Cortensor side: finding 11 below (Portal's 502 on forced tool calls), and one more
Portal error seen once: `502 router_v4_correlation_mismatch`, "Router V4 result did not
match the originating request." (request `gw-edbf25c2-a4bb-42ba-bd83-ff3c086f84bf`, Dec 15
about 07:47 UTC). The gateway refused a result it could not tie to our request, which is the
safe outcome, but the router side may be mixing up results.

---

## 1. Filed as #1253

**Title:** `llm(cortensor): the /api/v1/ to /api/v2/ base URL rewrite makes the router's v1-only trial and x402 completion routes unreachable`

**Environment**
- OpenMinion 0.1.26 from PyPI, Python 3.12.7, macOS 27.0.1 (arm64); reproduced again on 0.1.27 (Dec 17)
- Provider: `cortensor` (direct router), base_url `https://router1-m1.cortensor.app/api/v1/trial/completions`
- Router: router1-m1.cortensor.app, `GET /api/v1/about` on 2026-12-14 at 12:31 UTC: network `mainnet1`, `trial_enabled: true`, 1 trial request per 900 s, trial completion session 133

**Summary**
`CortensorProvider._normalize_cortensor_base_url` rewrites any `/api/v1/` path to `/api/v2/`.
The public router serves trial completions only under v1: its `/api/v1/about` lists
`/api/v1/trial/completions` and `/api/v1/trial/completions/<session_id>`, and lists v2 trial
routes only for `validate` and `delegate`. So the provider turns the configured
`/api/v1/trial/completions` into `/api/v2/trial/completions`, which returns nginx 404. The same
rewrite applies to `/api/v1/x402/completions`.

**Repro** (no key; one GET and one empty POST, no inference)
```python
from openminion.modules.llm.providers.cortensor.adapter import CortensorProvider
print(CortensorProvider()._resolve_completion_url(
    "https://router1-m1.cortensor.app/api/v1/trial/completions"))
# https://router1-m1.cortensor.app/api/v2/trial/completions
```
`POST https://router1-m1.cortensor.app/api/v2/trial/completions` returns HTTP 404 (nginx) in about 1 s.

**Expected:** explicit v1-only routes (`/api/v1/trial/...`, `/api/v1/x402/...`) are kept as
configured, or the provider fails at config time with a message saying the route is unsupported.

**Impact:** the trial route is the only keyless Cortensor inference path (Portal needs a key; a
router needs your own node and session), so a new builder cannot try the `cortensor` provider at
all without credentials, and the 404 does not say why.

**Suggestions**
- Rewrite only the plain completion routes (`/api/v1/completions[...]`), and pass `/api/v1/trial/` and `/api/v1/x402/` through unchanged.
- Note: we have not seen a completed trial response through any client. Our one direct v1 trial request (session 133 in the body) timed out at the router's proxy (504 after 301 s), so the payload shape the provider sends would also need a check against the trial route.

---

## 2. Filed as #1254

**Title:** `runtime: a key-less default agent stops APIRuntime from starting, even for runs that name another agent`

**Environment**
- OpenMinion 0.1.26 from PyPI, Python 3.12.7, macOS 27.0.1 (arm64); reproduced again on 0.1.27 (Dec 17)
- Fresh `OPENMINION_HOME`, `config init --provider echo`, then `setup --no-chat --agent portal --provider cortensor-portal --model oss-20b`

**Summary**
`openminion setup --agent portal --provider cortensor-portal` makes `portal` the default
agent. In a shell without `CORTENSOR_API_KEY`, `APIRuntime.from_config_path(...)` then fails
for every run, including `Agent(runtime=rt, agent_id="offline")` on the echo provider:
`ProviderError: OpenAI provider selected but API key is missing. Set providers.openai.api_key or export CORTENSOR_API_KEY.`

**Repro:** `repros/repro_2_keyless_default_agent.py` (throwaway home, no network). Setup itself
needs the key in the environment to run without prompts, but stores only `api_key_env`.

**Expected:** building a provider only for the agent a run uses (or lazily), or at least a
setup/doctor warning that the new default agent cannot start without `CORTENSOR_API_KEY`, and an
error that names the agent and the `default_agent` setting rather than "OpenAI provider".

**Impact:** adding a Portal agent next to a working local agent breaks the local agent too,
until the key is exported in every shell. The message points at OpenAI, not at the Portal agent.

**Suggestions**
- Construct providers per run target, not for `default_agent` at startup.
- Related, closed: #650 (invalid default agent selection hidden by constructing Echo).
- Related, open: #1209 (`setup --provider cortensor-portal` writing Portal settings into `providers.openai`), a different defect in the same setup path.

---

## 3. Filed as #1255

**Title:** `config: an unknown runtime.process_mode silently runs as daemon (in_process included)`

**Environment:** OpenMinion 0.1.26 from PyPI, Python 3.12.7, macOS 27.0.1 (arm64); reproduced again on 0.1.27 (Dec 17)

**Summary**
`base/config/parse.py::_normalize_process_mode` accepts `single-process`, `single_process`,
`inproc` and `in-process`, and maps every other value to `daemon`, with no warning. So
`in_process` (while `single_process` works), `inprocess`, `single`, `local` and typos all run
through the daemon route.

**Repro**
```python
from openminion.base.config.parse import _normalize_process_mode
for v in ["single_process", "in-process", "in_process", "inprocess", "sigle-process"]:
    print(v, "->", _normalize_process_mode(v))
# single_process -> single-process, in-process -> single-process,
# in_process -> daemon, inprocess -> daemon, sigle-process -> daemon
```

**Expected:** unknown values are rejected (or warned about) with the accepted list, and
`in_process` is accepted like `single_process`.

**Impact:** someone who sets process_mode to avoid the daemon (for example after hitting #603's
session-ownership error) can still be on the daemon route without knowing it. The same silent
fallback exists in other normalizers (`_normalize_channel_authenticity_mode`,
`_normalize_self_improvement_mode`), but process_mode has the costliest default.

**Suggestions**
- Warn on unknown enum values during config parse, or validate them in `openminion doctor`.

---

## 4. Filed as #1256

**Title:** `cli: setup --json is documented as a general flag but only works with --list-providers`

**Environment:** OpenMinion 0.1.26 from PyPI, Python 3.12.7, macOS 27.0.1 (arm64); reproduced again on 0.1.27 (Dec 17)

**Summary:** `openminion setup --help` lists `--json  Print machine-readable output` as a general
flag, but setup refuses it unless `--list-providers` is also given.

**Steps:** in a throwaway home, so nothing touches yours:
```bash
HOME=$(mktemp -d) openminion setup --no-chat --agent local --provider ollama --model llama3.1:8b --json
```

**Actual:** `Setup failed: --json requires --list-providers.`, exit code 2, nothing written (the
same on 0.1.26 and 0.1.27).

**Expected:** either JSON output for every setup run (useful for scripts that need the written
config path and agent id), or help text that says `--json` applies to `--list-providers` only.

---

## 5. Known: #990, #1123 (fix PR #1001)

`AgentOutputValidationError` carries `raw_text` and `validation_error` only; the failed run's
`stats`, `metadata` and `run_id` are lost. `repro_3_output_type_drops_stats.py` shows the same
echo run with and without `output_type`. The starter parses `result.text` itself so every run
still gets a receipt.

## 6. Known: #724, #909 (our numbers added as a comment on #724)

Local Ollama `llama3.1:8b`, OpenMinion 0.1.26, Dec 14:
- `forced_tools=["search_known_issues"]` with instructions asking for JSON: 3 model calls (entry, freshness_classify, reflect), **0 tool calls**, 18.5 s, an ungrounded JSON answer.
- Same tool forced, shorter instructions: 15 model calls (act 8, entry 3, judge 2, freshness 1, reflect 1), 2 tool calls, 29,472 input tokens, 86.3 s.
- `forced_tools=["read_issue"]` on two errors: 1 tool call each (8 model calls, about 80 s), both final answers in prose although the instructions asked for JSON.

## 7. Related to #726, #809, #835 (comment, not a new issue)

When the verifier blocks an answer, the user sees
`I couldn't provide a grounded current general answer because Missing live-data evidence for a freshness-sensitive answer.. Please retry with live data available so I can answer with sources and an exact date.`
The reason keeps its capital and final period inside the template sentence (`because Missing ...answer.. Please`), and the internal domain value `general` is shown to the user.

## 8. Known: #1087, #1050 (our comment added on #1087)

We hit this on Ollama, not only OpenRouter. Our agent was told to answer with one JSON object.
On Dec 14, local `llama3.1:8b`, OpenMinion 0.1.26: the agent read the right issue, then the
turn ended after 8 model calls and 83.7 s with
`[act] closure judgment unavailable; turn marked unverified and stopped.` as `result.text`
(the typed-state half of that is #1021).

Cause, as far as we can see: the closure judge returns its verdict through `submit_output`,
and `LLMCTLBridgeProvider` passes every tool call's arguments through
`_decode_bridge_json_like`, so a `final_answer` string that starts with `{` arrives as a dict
and `_normalize_closure_judgment` raises `judge.final_answer must be string|null`. The bridge
skips the decoding only when `is_cortensor_portal` (`_preserve_provider_tool_arguments`), so
Portal agents are safe and Ollama, OpenRouter and the others are not.
`repros/repro_6_json_final_answer.py` shows it without a model:
```
final_answer sent as:    str
final_answer after bridge: dict
closure gate: judge.final_answer must be string|null
```
Workaround we ship: ask for labeled lines instead of JSON, and parse them in code.

The same decoding reaches ordinary tools. A model that writes a `str` argument as JSON text
(our `save_report_draft` body, as `{"Summary": ..., "Actual": ...}`) gets a dict from
`_decode_bridge_json_like`, and the tool's own argument model rejects it.
`repros/repro_9_tool_string_arg_decoded.py` shows both steps. In one real run on Dec 14 the
saved draft's body was a printed Python dict (`{'Summary': ...}`); we did not find which
layer turned the rejected dict back into a string. Workaround we ship: the draft tool turns
a dict, or its printed form, into markdown sections.

## 9. Known: #725, fix PR #737 (server-side evidence added as a comment on #725)

The #725 thread has outbound-payload evidence (no `options.num_ctx`) and notes it is not
proof of server-side truncation. We measured that side. Setup: OpenMinion 0.1.26, Ollama
0.22.1 on macOS (24 GB), `llama3.1:8b`, the starter's two-tool agent, and a logging proxy
between OpenMinion and Ollama. True prompt sizes come from replaying each logged request
with `num_ctx` 32768 behind a unique first message, so no prompt cache shortens the count.

| Run | Act calls, true size | Ollama evaluated |
|---|---|---|
| default window (4,096) | 4,366 / 4,401 / 4,468 tokens | 3,685 / 3,720 / 3,788 |
| same weights, `num_ctx` 8192 (Modelfile variant) | 4,372 to 4,489 tokens (4 calls, 2 runs) | the same, whole |

Every non-act call was under 4,096 (398 to 3,274 tokens). About 3k tokens of each act
call is the 12,301-character system prompt. Each evaluated count is about 680 tokens
short, which matches the two earliest non-system messages: the user's request (819
characters) and the CURRENT TASK block (1,882 characters). So, as far as we can tell, the
act step lost both, and saw the request only where the last message ("Continue the active
task...") repeats it. `repro_7_ollama_no_num_ctx.py`
also shows that `provider_config_overrides: {"num_ctx": 8192}` is rejected on 0.1.26
(`ConfigError: Unsupported provider_config_overrides`), so until #737 lands the only fixes
are on the Ollama side: a Modelfile variant (`FROM <model>`, `PARAMETER num_ctx 8192`),
which `starter init` creates, or `OLLAMA_CONTEXT_LENGTH` for the whole server.

## 10. Known: #790, awaiting release (consequence, comment optional)

`_compact_tool_message_value` cuts each string field of a tool result at 1,200 characters
(16 items per list or mapping, depth 8). Our `read_issue` tool returned an 1,800-character
issue body. #603's results table starts after the cut, so the model never saw it and twice
offered `--reset-session`, the row that table shows failing with rc=1. Workaround we ship:
`read_issue` returns short fields (the opening, the quoted error lines, and the lines on what
works or fails), each under the limit, and the CLI flags a workaround that the issue's own
lines show failing.

## 11. New: Portal's 502 on forced tool calls voids OpenMinion's closure judge (both sides)

OpenMinion asks for every structured answer (closure judge, freshness classifier, fact
extraction) with one forced tool: `tools=[submit_output]`, `tool_choice` naming it, the
schema as its parameters (`modules/brain/adapters/llm/request.py`). When the model's
arguments do not fit that schema, Portal does not return them; it answers:

```
HTTP 502 {"error":{"message":"Model tool arguments do not match the advertised schema.",
 "type":"server_error","param":"choices[0].message.tool_calls[0].function.arguments",
 "code":"model_tool_contract_violation"}}
```

A 5xx is a provider error, so OpenMinion's `call_structured` raises at once
(`modules/brain/adapters/llm/runtime.py`), and `call_structured_with_retry`
(`modules/brain/retry.py`) never reaches its retry ladder of simpler schemas, which only runs
on an answer it can parse and reject. The judge then fails closed, and the run returns only
"[act] closure judgment unavailable; turn marked unverified and stopped".

Evidence, Dec 15 2026 (OpenMinion 0.1.26, `starter explain --profile portal`, `oss-20b`):

| When (UTC) | What | Result |
|---|---|---|
| 07:16 to 07:25 | agent run, request `056425c9de7a49beac3d5f6df6289683` | read #603 with a working tool call; judge got the 502 after 89 s; turn voided (543 s) |
| 07:25 to 07:37 | retry in a fresh session, request `f77698af03f74c7dbe7635b856f0e2ca` | same: judge 502 after 149 s (722 s); the freshness classifier got the same 502, and fact extraction got 502 "Model response did not contain the required tool call." |
| 07:46 to 07:57 | `repro_10`, the judge's real tool list, 3 tries per model | `oss-20b`: 502 `model_tool_contract_violation` twice (62 s, 58 s), once 502 `router_v4_correlation_mismatch` (3 s). `gemma4`: 200 with a valid `ClosureJudgment` twice (43 s, 45 s), once 504 `router_timeout` (437 s) |
| 07:57 to 08:07 | agent run on `gemma4` (`--model gemma4`), provider request `gw-17056169-b27d-4b28-9739-b6a50dd0a9c5` | entry call took 186 s; read #603 with a working tool call; the next act call got 504 "Router pool timed out." after 438 s, so the judge never ran (624 s) |
| 08:07 to 08:15 | the same, retried | the first call got the same 504 (`gw-23c767bd-819f-4f24-85aa-d473fbeec972`, 489 s) |

So on `gemma4` the judge passes, but every agent run on Dec 15 met Portal's router timeout
first: of 8 `gemma4` requests that day, 5 completed and 3 hit the 437 s timeout. Portal's
status page reported "Partial service disruption" all day (229 of 508 requests completed in
24 h at 08:20 UTC).

Gateway request ids: `gw-c60a0378-1312-451e-a9cc-85f54a73fb4f`, `gw-0816153c-11da-4c27-85f1-5ba0ee9ea954`
(the 502s), `gw-756fff9b-40bb-4db6-ab2a-4f19956cff44`, `gw-ccac7935-d461-4f22-9a56-b8b9ca80b16f`
(the passes). Neither 502 message appears in OpenMinion's code.

Suggested fixes, one per side:
- Portal: return the model's tool call as it came (200), or a 4xx that carries the raw
  arguments, so the client's own validation and retry can run; a 5xx tells clients the
  server failed when the model's output did.
- OpenMinion: treat a provider-side schema rejection (`model_tool_contract_violation`) like
  an invalid structured result, so the ladder of simpler schemas runs, or retry the judge
  once before failing closed.

What the starter does now: it reads the judge's error from OpenMinion's session store
(`diagnose.py`) and prints it instead of "closure judgment unavailable", and
`--model gemma4` runs the Portal profile on Gemma 4.

### Filed as #1257: the client side of finding 11

**Title:** `[0.1.27] brain: Portal's HTTP 502 to the closure judge's forced submit_output call skips the structured retry, so the judge fails closed`

**Revision and route**
- Live runs: OpenMinion 0.1.26 from PyPI, Dec 15 2026, Python 3.12.7, macOS 27.0.1 (arm64).
  `modules/brain/adapters/llm/request.py`, `modules/brain/adapters/llm/runtime.py`,
  `modules/brain/retry.py` and `modules/brain/schemas/closure.py` are byte-identical in 0.1.27.
- Provider `cortensor-portal` (`https://api.cortensor.app/v1`, OpenAI-compatible), model
  `oss-20b`, a free key.

**Phase:** the closure judge (`ClosureJudgment` through `call_structured_with_retry`), after an
act step that read one issue with a working tool call.

**The request:** `tools=[submit_output]` with the `ClosureJudgment` schema as its parameters and
`tool_choice={"type": "function", "function": {"name": "submit_output"}}`. The live runs'
request bodies were not captured. `repros/repro_10_portal_structured_502.py` rebuilds the same
tool list from OpenMinion's own code (`_TOOL_SCHEMA_SERVICE`, `structured_schema=ClosureJudgment`)
with a short judge-style conversation, and got the same 502 on `oss-20b` in 2 of 3 tries (the
third got a different 502, `router_v4_correlation_mismatch`).

**Steps to reproduce** (a free Portal key in `.env`):
1. The judge call alone, about a minute:
   `uv run --env-file .env python repros/repro_10_portal_structured_502.py 3 oss-20b`. It sends the
   judge's tool list three times and prints each answer; exit 0 when Portal returns the schema 502.
2. The whole turn: `uv run --env-file .env starter explain --profile portal "ValueError: Session 'cli-run' belongs to target 'api-user', not 'cli-user'"`.
   The agent reads #603 with a working tool call, then the run stops at the judge.

**What Portal returned:**
```
HTTP 502 {"error":{"message":"Model tool arguments do not match the advertised schema.",
 "type":"server_error","param":"choices[0].message.tool_calls[0].function.arguments",
 "code":"model_tool_contract_violation"}}
```
Gateway request ids `gw-c60a0378-1312-451e-a9cc-85f54a73fb4f` and
`gw-0816153c-11da-4c27-85f1-5ba0ee9ea954`.

**Actual, what OpenMinion did:** a 5xx is a provider error, so `call_structured` raises at once and
`call_structured_with_retry` never reaches its ladder of simpler schemas, which runs only on an
answer it can parse and reject. The judge failed closed and both agent runs returned only
`[act] closure judgment unavailable; turn marked unverified and stopped.` (runs
`056425c9de7a49beac3d5f6df6289683` and `f77698af03f74c7dbe7635b856f0e2ca`, 543 s and 722 s).
The 502 text appears only in the session store's events, not in the run's result.

**Counts, Dec 15:** `oss-20b`, all 5 judge calls got HTTP 502: 4 with this message (2 in the
agent runs, 2 in `repro_10`) and 1 with `router_v4_correlation_mismatch` (in `repro_10`).
`gemma4`, 2 of 3 returned a valid `ClosureJudgment` and one hit Portal's 504 router timeout.

**Expected:** a provider-side rejection of the model's structured arguments reaches the same
path as a structured answer OpenMinion rejects itself, so the simpler-schema ladder can run; or,
at least, the run's result names the provider error instead of only "closure judgment
unavailable".

**Related:** #1230 (Groq rejects a whole `submit_output` request with HTTP 400 before
OpenMinion's validation runs), #1087 (JSON final answers void the judge on other providers),
#1021, #1119, #1130 (closure-judge failures with other causes). Portal's side (return the tool
call, or a 4xx that carries the raw arguments) goes to Cortensor.

**Workaround, kept separate:** Cortensor Starter reads the judge's error from the session store
and prints it, and `--model gemma4` runs the Portal profile on Gemma 4.

### Duplicate searches run (Dec 17, issues opened after Dec 14)
`trial`, `"API key is missing"`, `process_mode`, `"list-providers"` (no results), `portal`
(#1209, setup overwriting `providers.openai`, a different defect from finding 2; #1211, the
Cortensor provider re-POSTing on offchain pending, unrelated), `submit_output` (#1230, related
to finding 11 above). Control query `cron` returned 5 results.

---

### Duplicate searches run (Dec 15, GitHub search, issues and PRs)
`"advertised schema"` (1 hit, #925, where the phrase is in a maintainer review about hiding a
field from the schema, not this error), `portal 502` (#888 retries, unrelated), `portal
"closure judgment"` (#1087, the JSON decoding in finding 8). Closure-judge failures with other
causes are open as #1021, #1119, #1130 and #925; #926 explains the harmless
`context.manifest.validation_failed` warning that precedes every judge call.

### Duplicate searches run (Dec 14, GitHub search, issues and PRs)
`trial completions`, `api/v1 api/v2 cortensor`, `_normalize_cortensor_base_url`, `x402`,
`"API key is missing"`, `default agent api key missing`, `default agent provider startup`,
`process_mode`, `single-process daemon config`, `"--list-providers"`, `setup --json`,
`output_type validation`, `AgentOutputValidationError`, `forced_tools`,
`"Missing live-data evidence"`, `"grounded current"`, `llama3.1 ollama pulled`,
`"closure judgment unavailable"`, `approval invalid arguments`, `approval before validation`,
`confirmation missing required arguments`, `num_ctx`, `context window ollama`,
`OLLAMA_CONTEXT_LENGTH`, `context_length ollama`, `ollama truncated prompt`,
`TOOL_MESSAGE_STRING_LIMIT`, `tool result truncated`, `truncation tool message`,
`_decode_bridge_json_like`.
