# Building Blocks Tested — RegimeDesk

Environment: OpenMinion **0.1.25** (PyPI), Python 3.12.3, Linux.
Project: `regimedesk` (this directory). Test suite: **51 tests, all
passing** (`.venv/bin/python -m unittest discover -s tests`), including
full offline integration runs on the real runtime
(`tests/test_agent_offline.py`).

## Summary by building block

| Block | Exercised how | Result |
|---|---|---|
| Agent execution | 3-phase workflow (draft → skeptic → finalize) in one session; `Agent` context manager; `run_stream` with `on_delta` | ✅ Works. 113 stream events per full run. |
| Models / providers | Scripted OpenAI-compatible local endpoint via `openai` provider; live switches wired for `cortensor-portal`, `openrouter`, `zai`, `ollama`, `openai` | ✅ Works, with findings B1, B7, B10. |
| Tools | 5 `@tool` functions: 4× `READ_ONLY` idempotent, 1× `WRITE_SAFE` non-idempotent; JSON pass-through between tools; instructive `ValueError`s | ✅ Works. Tool results arrive wrapped (B9). |
| Permissions | `approval_callback` gates `save_briefing`; yes / no / interactive modes; denial persists nothing | ✅ Works, denial surfacing is rough (B3). |
| Sessions | Same `session_id="regimedesk-daily"` across draft and finalize `Agent` instances; second run recalls first | ✅ Works; tool payloads are not replayed (B5). |
| Memory | Session continuity (short-term) + app-owned JSONL store read via `recall_briefings` tool (long-term) | ✅ Works. "What changed" compares against stored verdicts. |
| Typed output | Pydantic `output_type` for `RegimeBriefing` and `SkepticNote`; validation-failure fallback render | ✅ Works; subagent capture differs from main agent (B6). |
| Delegation | `subagent()` skeptic child with bounded instructions + typed output; failure degrades gracefully with `skeptic_error` diagnostics | ✅ Works after B6 adjustments. |
| Diagnostics | `run_stream` events, `stats` (llm_calls/tool_calls/tool_errors/duration), `ProviderError`/`TurnTimeoutError`/`AgentOutputValidationError` handling, `openminion doctor`-style `check` command | ✅ Mostly; token stats read 0 without provider usage (B8). |
| Tasks / skills | Not used — the workflow is a fixed pipeline; OpenMinion's internal task framing still ran (see B4) | ⚪ Not exercised by design. |

## Findings (bugs and rough edges)

### B1 — Built-in `StubProvider` cannot be selected from config

`openminion` registers a stub provider internally, but a config-based
`Agent` run rejects it:

```
PROVIDER_ERROR: Unknown provider 'stub'. Supported: anthropic, cerebras,
claude, cortensor, echo, groq, ollama, openai, openrouter
```

Repro: set `"provider": "stub"` for the agent in `.openminion/agents.json`
and run any `Agent`. The `echo` provider is selectable but cannot emit
tool calls, so the SDK ships **no config-selectable deterministic test
provider**. Every builder who wants offline tests must stand up their
own OpenAI-compatible endpoint (as we did) or spend real model calls.
*Suggestion:* allow `stub` (or a scripted-response provider) in config
validation, or document the local-endpoint pattern as the official
testing route.

### B2 — Bracketed IPv6 in `NO_PROXY` crashes local-endpoint runs

With `NO_PROXY` containing `[::1]` (a common default), calls to a
`127.0.0.1` provider base URL raise
`InvalidURL: Invalid port: ':1]'` from the SDK's HTTP layer. Repro:
`NO_PROXY='[::1],localhost'` + any local OpenAI-compatible base URL.
Workaround (in `regimedesk/agent.py::_fix_no_proxy`): strip bracketed
entries and pin `127.0.0.1,localhost`. *Suggestion:* sanitize proxy env
in the SDK HTTP client, or surface a clearer error naming the variable.

### B3 — Approval denial is indistinguishable from model schema failure

When `approval_callback` returns `False` for a gated write, the turn
ends and `Agent.run` raises `AgentOutputValidationError` whose
`raw_text` is the runtime's own sentence:
`"openminion: Confirmation denied. The action was not run."` — with
empty `stats`. A caller cannot distinguish "operator said no" from
"model produced bad JSON" without string-matching `raw_text` (we do
exactly that, plus cross-check our approval log). *Suggestion:* a typed
`ApprovalDeniedError` (or `run_state="approval_denied"`), and preserve
partial stats for the turn.

### B4 — Internal-call overhead and opaque closure-judge failures

One 3-phase briefing run made **29 model HTTP requests**: per turn, the
runtime issues a task-framing structured call, the freshness-routing
classifier (**twice**, identical), the main loop calls, and a closure
judge. The finalize turn alone reports `llm_calls=13` for 5 tool calls.
That is a real cost multiplier for metered providers and is invisible
until you instrument the endpoint. It is also a latency multiplier: on
a 1.5-vCPU VM running a local `qwen2.5:3b` via Ollama (~0.75 tok/s
generation), a single freshness-classifier call ran past 500s, and a
full run died on the provider timeout (`Provider failed: TIMEOUT …
ollama request timed out`) long before the 900s turn budget. Small
local models are effectively unusable with this turn shape on modest
hardware; hosted free models handle it fine.

When the closure judge's answer is unusable, 0.1.25 "fails closed":
the turn is marked unverified with text like "closure judgment
unavailable; turn marked unverified and stopped" — but nothing identifies
which internal call failed or what shape was expected, so debugging a
custom/local model against the runtime is trial and error. *Suggestion:*
name the failing internal stage and include the expected schema in the
error; consider de-duplicating the double freshness classification.

### B5 — Session continuity carries conversation, not tool payloads

Phase 3 creates a new `Agent` with the same `session_id`. The prior
turn's assistant text is present, but phase 1's **tool results are not
replayed** as tool messages — the finalize agent re-fetches all data
(verified in request logs). That is defensible (fresh data), but
multi-phase workflows must be designed to pass evidence explicitly or
refetch; nothing in the session API tells you which parts carry over.
Related: the user prompt is repeated both verbatim and JSON-escaped
inside a `CURRENT TASK` envelope in later requests; naive text parsers
(including our first `_extract_skeptic`) break on the escaped copy.
*Suggestion:* document what session continuity replays, and consider a
structured channel for handing tool evidence between phases.

### B6 — Typed-output capture differs between main agent and subagent

The main agent's plain-JSON text answer validated against
`RegimeBriefing` (after one silent identical retry). The skeptic
**subagent** with `output_type=SkepticNote` did not capture a plain-text
JSON answer: its entry call offers only `submit_output`, and the note
is captured only when returned via that tool call. Additionally, if the
freshness classifier answers `browse_then_answer` for a tool-less
subagent, the child turn produces no output at all — evidence-only
children need `direct_answer`, with no SDK warning when they don't get
it. *Suggestion:* one documented capture contract for typed output
across main and delegated runs, and a guardrail when a tool-less child
is routed to a browse-first mode.

### B7 — Provider preset cost traps

The `zai` setup preset defaults to the **paid** `glm-5.2`; the free
`glm-4.7-flash` must be passed explicitly (`openminion setup --provider
zai --model glm-4.7-flash`). The `cortensor-portal` preset is documented
as slow/unstable with no automatic retry — fine for a hackathon, but
builders should budget turn timeouts accordingly (we default to 240s).
*Suggestion:* mark paid default models in preset listings.

### B8 — Diagnostics gaps: event typing and zero token stats

`run_stream` events arrive as a mix of dicts and objects (e.g.
`PhaseStatus`) without a stable documented `type` discriminator we
could rely on; we fell back to class names. `stats` reports
`input_tokens=0, output_tokens=0` whenever the provider omits usage
metadata (our local endpoint reports zero usage; cf. openminion issue
#773 on telemetry) — `llm_calls`, `tool_calls`, `tool_errors`, and
`duration_ms` were accurate and genuinely useful. *Suggestion:* publish
the stream-event schema; report tokens as `null` when unknown rather
than 0.

### B9 — Tool-result wrapping and the 4,000-char result budget

Tool outputs reach the model wrapped as
`{"outputs": {"data": <return>}, "summary": "Tool executed successfully"}`,
and `runtime.agent_loop_tool_result_max_chars` defaults to 4000. Our
design summarizes listings into a compact breadth payload before the
model sees them; returning raw top-100 listings would be truncated.
Builders should know to summarize inside tools. *Suggestion:* document
the wrapping and budget where `@tool` is documented.

### B10 — Config plumbing

`python -m openminion config init --provider echo --force` works, and
patching `.openminion/agents.json` (provider, `base_url`, `api_key_env`,
model) is a reliable programmatic route — our `ensure_config` does
exactly this and is covered by the integration tests. `openminion
setup --provider <preset> --model <m> --no-chat` is the documented
equivalent for humans.

## External API findings (CoinMarketCap, not OpenMinion)

- The keyless public API returns `status.error_code` as **int** `0` on
  global-metrics but **string** `"0"` on listings. Treating only int 0
  as success silently breaks breadth fetching; we normalize with
  `int()` coercion (regression test:
  `test_string_error_code_zero_is_success`).
- Anonymous rate limits are tight: HTTP 429 and error codes 1008–1011
  occur in normal use. 15s/30s/60s backoff recovered every observed
  case; the agent never fabricates data when the API is unavailable.

## Evidence index

- Full workflow, approvals, memory recall, denied-save honesty:
  `tests/test_agent_offline.py` (real runtime, fixture-backed data).
- Brain state machine incl. escaped-envelope regression (B5):
  `tests/test_scripted_model.py`.
- Classifier rule table and band edges: `tests/test_regime.py`.
- CMC parsing + 429 handling: `tests/test_cmc_parse.py`.
- Real live-data run output: `examples/sample-briefing.md`
  (Risk-Off, 2026-12-08; BTC dominance 55.24%, breadth 45.0%).
- Run diagnostics from that run: `llm_calls=13, tool_calls=5,
  tool_errors=0`, one `save_briefing` approval, 113 stream events.
