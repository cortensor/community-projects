# What We Learned — MinionHelp on OpenMinion 0.1.25

Actionable product feedback from building a real agent with the SDK.
Each item was verified live on 2026-12-04 (Python 3.12.3,
`openminion==0.1.25`, Groq provider) unless marked otherwise.

## Findings (verified live)

### 1. Fresh-folder `Agent()` fails: `ConfigManagerError: config file not found: .openminion/agents.json`

**Repro:** in an empty folder, `Agent(instructions=..., tools=[...])` then
`.run(...)` raises `ConfigManagerError` because no project-local config
exists. Copying `~/.openminion/agents.json` into `./.openminion/` fixes it;
so does running `openminion config init` first. MinionHelp works around it
by generating the config automatically (`minionhelp.agent.ensure_config`).

**Feedback:** the quickstart ("empty folder to a small tool-using agent")
never mentions this step — step 2 says "run guided setup", but a reader
who skips straight to step 3's `app.py` hits a wall with no pointer to the
fix. The error message should say which command creates the file, or
`Agent()` should create a default config on first use.

### 2. The documented Groq default model is gone: `llama-3.3-70b-versatile` 404s

**Repro:** with a valid Groq key, a run with the provider default model
fails: `groq request failed with HTTP 404: The model
'llama-3.3-70b-versatile' does not exist or you do not have access to
it.` The live Groq model list for this key has 11 models; the working
chat models are `openai/gpt-oss-120b`, `openai/gpt-oss-20b`,
`qwen/qwen3.8-27b`, `allam-2-7b`. MinionHelp defaults to
`openai/gpt-oss-120b` (verified live).

**Feedback:** `setup_catalog.py` and the provider config still list
`llama-3.3-70b-versatile` as Groq's recommended model. The recommended
model should be resolved against the live model list at setup time, or at
least the setup flow should warn when the recommended model 404s.

### 3. httpx + the VM egress proxy: `InvalidURL: Invalid port: ':1]'`

**Repro:** with the stock environment, any httpx request through the
egress proxy fails before connecting: `InvalidURL Invalid port: ':1]'`.
Root cause: the `no_proxy` list contains IPv6 bracketed entries
(`[::1]`, `*[::1]`, `[fd8b:...]`); httpx's `no_proxy` parsing chokes on
them, while curl and Node tolerate them. Trimming `no_proxy`/`NO_PROXY`
to drop bracketed/wildcard entries fixes it immediately (Groq then
answers HTTP 200).

**Feedback:** this is arguably an httpx bug, not OpenMinion's — but
OpenMinion is the surface where SDK users meet it, and the provider
error (`PROVIDER_ERROR ... InvalidURL`) gives no hint that the proxy env
is the cause. A startup check that validates proxy env parsing (or a
clearer error mapping) would save builders an hour of debugging.
MinionHelp sanitises the env at startup (`minionhelp/auth.py`).

### 4. Docs version drift: claimed 0.1.22 drift did NOT reproduce

The scout report suggested a 0.1.22-vs-0.1.25 drift in the docs. Checked
against this build's 42-page snapshot (fetched live 2026-12-04): **no
0.1.22 string appears anywhere**. The only other version named is 0.1.0,
as "Released 0.1.0" annotations on CLI subcommands — legitimate history,
not drift. The `check_version` tool still lists every version it finds so
a real drift would surface automatically, but in this snapshot there is
none to report. Lesson recorded honestly: a finding is only a finding
when it reproduces against the artifact you actually ship.

### 5. `Agent(model=...)` overrides the model but NOT the provider

**Repro:** with a Groq-created config, running with
`--provider openrouter --model nvidia/nemotron-3-ultra-550b-a55b:free`
fails immediately: `ProviderError: Groq provider selected but API key is
missing. Set providers.groq.api_key or export GROQ_API_KEY.` — even
though a valid OpenRouter key is in the environment. Root cause, read in
`openminion/modules/llm/providers/factory.py`: the provider is resolved
from the default agent entry in `agents.json`
(`_resolve_default_provider_name` reads
`config.agents[default_agent_id].provider`); the `model=` argument only
reaches the provider as `override_model` in the turn payload. So the
provider is a config property, not a call-time property. MinionHelp
works around it by patching `agents.json` on every run
(`minionhelp.agent.ensure_config` sets every agent entry's `provider`
and the provider's own `model` to the requested values).

**Feedback:** a builder who passes `model=` reasonably expects the
provider to follow the model. Either the provider should be inferred
from the model string, or `Agent(model=...)` should raise when the model
belongs to a different provider than the config's default.

### 6. Typed output is model-dependent: the schema is not shown, and some models ignore the JSON instruction

**Repro:** with `output_type=Answer`, OpenRouter Nemotron 3 Ultra
returned a good, well-structured markdown answer to the Cortensor
config question — but not JSON — so the turn failed validation
(`AgentOutputValidationError: Reply did not validate against Answer`),
twice (fresh session, and again after the system prompt was given an
explicit JSON skeleton with "return a single JSON object and nothing
else"). Groq `openai/gpt-oss-120b` returned valid typed JSON on the same
question shape (see the model table below). The refusal-like text
"I could not safely update the task conditions" also appeared twice
(once with 120b, once with Nemotron) as the raw reply on failed turns —
it looks like a brain fallback when the turn goes sideways, not a model
safety refusal.

**Feedback:** this is issue #853 in the wild: the Pydantic schema is
never shown to the model, so compliance depends on the model's
willingness to follow a prose instruction. An explicit JSON skeleton in
the instructions helps some models and not others. Showing the schema
(or using the provider's structured-output mode where available) would
make typed output reliable instead of model-lottery.

### 7. The brain's `task_update` sidecar is ignored by the models — and it eats the answer

**Repro:** on multi-tool docs questions, every model tested
(gpt-oss-120b, gpt-oss-20b, qwen3.8-27b, Nemotron 3 Ultra) produced a
good answer and still failed. Root cause, read in the SDK source
(`modules/brain/loop/context/task_entry.py` + `task_context.py`): the
brain attaches a `task_update` field to every tool schema at entry and
requires it on exactly one tool call per response
(`with_task_update_schema`: "Include task_update on exactly one entry
tool call per response"). When a response has no `task_update` and a task
is active (or an update is pending), `resolve_entry_task_update` raises
`ValueError` and the brain replaces the model's answer with the canned
clarify text: "I could not safely update the task conditions. Please
restate the current task and its required conditions." Verified in the
session DB (`.openminion-home/.openminion/state/brain/sessions.db`):
**zero of ~20 tool calls across the bench runs carried a `task_update`
argument** — the models never emit it, even though the schema
description tells them to. The stored assistant turns confirm the two
failure shapes: (a) the canned clarify text (120b, bench3), (b) a good
markdown answer stored but rejected by the CLI's typed-output
validation because it was not JSON (Nemotron, bench2).

**Workaround in MinionHelp:** the system prompt now carries an explicit
step 0 telling the model to include `task_update` on its first tool call
(`operation: start`, `expected_revision: 0`, `user_quote` copied
verbatim, one-line `objective`). Live result: **the models still never
emit `task_update`** (session DB: 0 of ~25 tool calls across all bench
runs) — the instruction does not get followed. But the failure is
nondeterministic: the same question sometimes lands as a markdown answer
and sometimes as the canned clarify. So the CLI now (a) retries once in
a fresh session when the canned clarify appears, and (b) falls back to a
structured answer rebuilt from the reply + the docs the agent actually
fetched when the model returns markdown instead of JSON
(`minionhelp.agent.answer_from_markdown`, citations capped at 3, real
page text, confidence 0.5, fallback declared). Both fired live on the
Cortensor-provider question: attempt 1 canned, retry produced markdown,
fallback rebuilt it with genuine citations. The fallback also rejects
brain stop notices ("Stopped: turn time limit reached...") as answers.

**Feedback:** the failure is silent and misleading: the user sees a
request to restate their task when the real problem is a missing
internal bookkeeping field the model was never effectively told to
provide. The brain should either fill `task_update` itself from the
user input (it already has the verbatim text) or surface the real
cause instead of a clarify question.

**CORRECTION 5 Dec (session-DB forensics, demo Q1 takes):** #7's "models
never emit it" is wrong in the important direction. Re-reading
`resolve_entry_task_update` (`task_context.py:160`): on a FRESH session
with no active task, a response with NO `task_update` at all does NOT
raise — it auto-creates a verbatim task (revision 1). The canned
clarify fires only when a patch IS present but fails strict validation
(`TaskContextUpdate`, `extra="forbid"`, `strict=True`). Verified offline
against the real SDK (tests in `tests/test_minionhelp.py`, 5 Dec):
no-patch PASS; exact step-0 shape PASS; operation `update` on a fresh
session, `expected_revision` 1, paraphrased `user_quote`, missing
objective, any extra field, string `"0"` revision, `cancel` + tool call
— all FAIL with `ValueError`/`ValidationError` → canned clarify.
Session evidence: take 4 attempt 1 (`minionhelp-demo-q1d`, 120b) died at
entry in 39s with just 2 LLM calls (1,476 prompt tokens) and a
`task_context.rejected: invalid_or_missing_update` event; its retry
(`demo-q1d-r1`) passed entry and ran a full 12-call act loop (59,904
prompt tokens) before Groq rate-limited it — same question, same model,
nondeterministic patch. Consequence: step 0 was flipped 5 Dec to tell
the model to OMIT `task_update` on the first turn of a fresh session
(omission is the verified-safe path) and to use the exact shape only if
a tool schema insists. See #14.

### 8. The brain has its own 300s turn clock, separate from the `run()` timeout

**Repro:** a docs turn with `--timeout 600` still died at exactly 300s:
the turn's answer became "Stopped: turn time limit reached (300s/300s).
Continue in a new turn to resume, or narrow the scope." Root cause:
`runtime.brain_turn_timeout_seconds` in `agents.json` (default 300),
read by the brain runner's tick budget — the `timeout_seconds` passed
to `Agent.run()` is only the outer bound. MinionHelp patches
`brain_turn_timeout_seconds` to the operator's `--timeout` on every run
(`ensure_config`). Verified: the config now reads 600 and the re-run
passed 300s without the stop notice.

### 9. The model invents config details even when the docs are in front of it

**Repro (live, 4 Dec, gpt-oss-120b, Cortensor-provider question):** the
answer told the user to edit `openminion.json` (the real file is
`agents.json`), set `"base_url": "https://api.cortensor.com/v1"` and
`"model": "cortensor-large"` — none of which appear in the docs the
agent fetched. The citations attached were genuine pages with genuine
quotes, but the quotes do not support the invented values. The
instruction "Never invent a URL, a version number, or an API name" was
in the system prompt and was ignored. Citation verification did not
catch it either: the checker peer's reply failed typed validation too
("checker reply did not validate as a typed check"), so the one checked
citation came back NOT FOUND and the rest stayed unverified.

**Feedback:** docs-grounding is only as strong as the model's
compliance, and on 0.1.25 with the models tested here compliance is
poor. A citation that does not actually support the claim it is attached
to is worse than no citation — the checker needs to compare quote
against claim, not just re-fetch the URL.

### 10. The Groq key's daily token budget does not survive a day of brain turns

**Repro (live, 4 Dec, ~09:20 WIB):** after ~8 model turns, Groq
refused `openai/gpt-oss-120b` with `RATE_LIMITED: ... tokens per day
(TPD): Limit 20...` (org `org_01m7vt1vxyeadsr5pvg5cv7h2p`, service tier
`on_demand`). The brain makes several LLM calls per turn (entry,
freshness, plan, act, judge, reflect) with long contexts, so one docs
question burns far more tokens than one chat call. The CLI surfaced the
provider error cleanly (`provider failed: RATE_LIMITED: ...`) and exited
non-zero; the remaining verification switched to OpenRouter Nemotron,
which kept working. Lesson for builders: budget tokens per TURN, not
per call — and keep a second provider wired, because the first one will
run dry mid-demo.

**TPM is a rolling window, and dense turns trip it (live, 4 Dec,
~10:10 WIB).** After the benchmarks, probes, and back-to-back video
takes, both `qwen/qwen3.8-27b` and `openai/gpt-oss-20b` started failing
turns with Groq HTTP 413 ("Request too large ... on tokens per
minute") — the same models had completed full turns minutes earlier,
and the 20b turn died ~5 minutes into the request. The failure is the
provider's per-minute token budget, not the model or the SDK: turns
that run back-to-back (a retry immediately after a canned clarify, or a
verification turn right after a long main turn) spend their budget in a
tight window. Space turns out by minutes, or the run dies mid-turn
with no partial answer. This is why the demo video takes are recorded
one at a time with a pause between them.

### 11. The APIRuntime draft path cannot run on the free tier at all

**Repro (live, 4 Dec):** `minionhelp.py draft-issue` (APIRuntime path)
failed on every free model tried: qwen3.8-27b → HTTP 413 "Request too
large ... tokens per minute"; gpt-oss-20b → HTTP 413 likewise;
allam-2-7b → HTTP 400 "tool calling is not supported with this model";
gpt-oss-120b → TPD rate limit; OpenRouter Nemotron → free daily
requests exhausted. The draft payload itself is tiny (title + context +
one short system prompt), so the 413 comes from the brain context the
runtime assembles around it — the session state is only ~5KB, ruled out
by reading the session DB. The high-level `Agent` ask path works on the
same models, so the lower-level path is specifically heavier. The
approval flow itself is proven elsewhere (the ask path's approval gate
fired live and an EOF denial stopped the turn; the decision rule and the
draft-only tool are unit-tested), but the end-to-end APIRuntime draft
with a live approval has not completed on any free model.

**Feedback:** the lower-level path is the one a builder reaches for
when the high-level agent is too slow or too opinionated — and it is
the path that most needs a small, cheap model. If it only runs on
paid-tier models, that should be stated in the APIRuntime docs.

### 12. A third provider saves the day: SandBase via the custom OpenAI-compatible preset

**Repro (live, 4 Dec, ~11:00 WIB):** by late morning every free
provider was exhausted or blocked — Groq 120b and qwen hit their daily
token budgets (TPD 20k), gpt-oss-20b 413s on per-minute tokens and
400s with "Tool choice is none, but model called a tool",
OpenRouter's free daily requests (50/day) ran out, and Inferway's
free text use returned HTTP 403 `account_benefits_restricted` ("Free
text use is temporarily restricted"). SandBase
(`deepseek/deepseek-v4.1-flash:free`, OpenAI-compatible at
`https://api.sandbase.ai/v1`) still answered: a direct tool-call probe
returned `finish=tool_calls` with the correct function and arguments
in 3.0s, and a full `ask` turn completed exit 0 in ~4 min with a
correct cited answer. Wiring it took the SDK's
`custom-openai-compatible` preset (`openminion setup --provider
custom-openai-compatible --base-url ... --model ... --no-chat`): the
agent's provider becomes the `openai` runtime adapter and the model
connection is keyed by the preset id, with the key env
`OPENAI_COMPATIBLE_API_KEY`. Note the preset's credential env is
shared — a second custom endpoint would collide on it. The CLI now
supports `--provider sandbase` alongside groq and openrouter.

**Feedback:** the preset system is the right escape hatch, but
`openminion config init --provider` does not accept custom presets
and has no `--base-url` flag — a builder has to discover `setup`
separately. `config init` should accept the preset id and a base URL.

### 13. A reasoning model can exhaust the brain's per-turn token budget on a docs turn

**Repro (live, 4 Dec, ~11:00 WIB):** a Q1 docs turn on SandBase
DeepSeek V4.1 Flash ended with the answer "The task, messages and
tool schemas exceed the remaining token budget. Split the task or
increase its budget before continuing." The same question completed
on Groq 120b and qwen. Cause: the brain caps each turn at
`max_total_llm_tokens=100_000` (hardcoded in
`modules/brain/config.py`, not a config field), and a reasoning model
spends that budget on long reasoning traces — several LLM calls per
turn (entry, freshness, plan, act, judge, reflect), each carrying the
growing history plus its own reasoning, add up fast. The fetched docs
are not the problem: `fetch_doc` already truncates pages to ~4000
chars. The budget error is raised by the request-boundary guard
(`task_request_output_limit`) when the next call's estimated context
no longer fits what is left. Lesson: on a reasoning model, keep docs
turns narrow (one question, few fetches) or the turn dies with a
budget error instead of an answer — and the CLI surfaces it as the
answer text via the markdown fallback, which is misleading. A future
fix: detect the budget-error text in `answer_from_markdown` and fail
the turn instead of presenting it as an answer.

### 14. The canned clarify is a MALFORMED patch, not a missing one — and omission is safe

**Forensics (5 Dec, no live LLM — Groq budgets exhausted):** the 5 Dec
Q1 takes were dissected in the session DB instead of re-run. Two
failure shapes in one question (Q1, 120b, take 4):
(a) `minionhelp-demo-q1d` — entry died in 39s, 2 LLM calls, 1,476
prompt tokens, event `brain.task_context.rejected:
invalid_or_missing_update`, stored assistant turn = the canned clarify.
Working-state snapshots prove it was a fresh session
(`resolved_task_context: null`, `task_context_needs_update: false` at
turn start) and the entry path was `act` with tool call `search_docs`.
(b) `minionhelp-demo-q1d-r1` — same question passed entry and ran a
full adaptive act loop: 12 LLM calls, 12 iterations, repeated
`search_docs`/`fetch_doc` (one fetch failed `IncompleteRead(0 bytes
read)`), 59,904 prompt tokens, then died on Groq rate limit
(`llm_error` / "Turn failed"). One bad Q1 can burn ~62k tokens —
3x the 20k Groq daily budget — inside a single attempt, so the
3-attempt CLI retry cannot protect the budget once a spin starts.

**Mechanism (SDK source, verified by unit test, not by live run):**
`resolve_entry_task_update` auto-creates a verbatim task when the
entry response carries NO patch on a fresh session — omission is safe.
It raises only when a patch is present and fails `TaskContextUpdate`
validation (`extra="forbid"`, `strict=True`): `operation` must be
`start` (not `update`) on a fresh session, `expected_revision` must be
the integer `0`, `user_quote` must be a verbatim substring of the user
input, `objective` is required for a new task, no extra fields, no
string `"0"`. 8 shapes tested offline against the real 0.1.25 code
(`tests/test_minionhelp.py`): 2 pass (no-patch, exact step-0 shape),
7 fail. The old step-0 instruction ("include task_update on your
first tool call") pushed the model to roll those dice every turn.

**Fix applied 5 Dec (prompt-only, untested live — first live test is
the 6 Dec 07:30 retry):** step 0 in `minionhelp/agent.py` now tells
the model to OMIT `task_update` on the first turn of a fresh session
and gives the exact valid shape only as a fallback if a tool schema
insists, with the failure modes named. Regression tests pin the
contract (`tests/test_minionhelp.py`, 51/51 green 5 Dec).

**Open (not fixed):** the act-loop spin — after a good entry the model
can re-search 12 times without answering (here because `fetch_doc`
kept failing). The SDK's own caps do not protect a Groq day:
`max_total_llm_tokens` is hardcoded 100,000/turn,
`agent_loop_max_steps` 100, `max_calls_per_run` 160 (in
`.openminion-home/.openminion/agents.json`). A per-turn call/token
cap low enough to stop a spin would also risk killing good turns
(a good Q1 needs ~10k tokens and ~6-8 ticks), so no cap was changed
blindly — the 6 Dec retry keeps the cron's stop-on-clarify rule and
should be watched for a second spin before any cap is tuned.

### 15. The Q1 token-budget death is a fetch-failure retry spin — and the fix moved the failure to the closure judge

**Forensics (5 Dec, session-DB dissection of the 10:42 SandBase Q1 turn,
`minionhelp-demo-q1d`, 16 LLM calls / 23 tool calls / 92,319 of the
100,000-token turn budget):** every live `fetch_doc` failed with
`IncompleteRead` (openminion.com closes the connection mid-body; one
fetch read 68,634 bytes before the cut), so the model re-searched and
re-fetched the same 3 URLs (providers/ ×2, configuration/ ×2, cortensor
example ×3) instead of answering from the snapshot snippets it already
had. Each retry appended to the turn history, so prompt tokens per call
grew 2,050 → 7,420 and the total hit 92,319 — then the
request-boundary guard (`task_request_output_limit`,
`modules/brain/loop/context/task_budget.py`) refused the final answer
call and its error text became the "answer" via the markdown fallback
(confidence 0.50, citations unverified). The budget itself is
`max_total_llm_tokens=100_000`, hardcoded as the default in
`modules/brain/config.py` (`_default_budgets`) but overridable with the
env var `OPENMINION_BRAIN_MAX_TOTAL_LLM_TOKENS`
(`services/brain/constants.py` + `services/brain/metadata.py`).

**Fix applied 5 Dec (code + tests, 62/62 green):**
(a) `fetch_doc_live` uses the partial body on `IncompleteRead` when it
decodes to real text (≥500 chars), and the `fetch_doc` tool falls back
to the local snapshot text for that URL (marked as snapshot, truncated
to 4000 chars) when the live fetch still fails — the model gets real
page text on the first fetch instead of a failure string.
(b) The CLI defaults `OPENMINION_BRAIN_MAX_TOTAL_LLM_TOKENS` to
200,000 (`minionhelp.py: apply_brain_budget_default`, setdefault so an
operator override wins).
(c) `answer_from_markdown` now rejects the budget-error text and the
closure notice as answers (previously both were presented with
confidence 0.5), and the CLI retries a closure-gate failure in a fresh
session, mirroring the canned-clarify retry.

**Live verification (SandBase, funded key, 2 attempts — the budget death
is fixed, the turn now dies later):** attempt 1 (`demo-q1fix`, 11 LLM
calls, 9 tool calls, 67,713 tokens, no guard trip; citations carry real
snapshot text) ended at the closure gate — the judge's structured-output
call (`ClosureJudgment` JSON) came back unstructured, the brain
fail-closed with "[act] closure judgment unavailable", and the act
loop's final text was discarded. Attempt 2 (`demo-q1fix2`, 15 calls /
99,752 tokens) failed the closure gate the same way; the new CLI retry
fired correctly (attempt 2 of 3, fresh session `demo-q1fix2-r1`), but
that turn SPUN — 34 tool calls, mostly brand-new search queries, 20 LLM
calls, 183,649 tokens — and re-hit the budget guard at the 200k cap.
The CLI then failed cleanly (exit 1, error printed, no fake answer).

**Open (not fixed — the next fix):** the act-loop exploration spin.
The snapshot fallback stops the *same-URL* re-fetch loop, but nothing
stops the model issuing new searches forever (17 distinct queries in
the r1 turn). The next change should bound exploration from the
MinionHelp side — e.g. after ~8 docs-tool calls, `search_docs` /
`fetch_doc` return a "you have enough material, answer now" nudge, or
refuse further searches once 3+ pages are fetched. Also open: the
closure judge failed 2/2 on DeepSeek V4.1 Flash for this question, while
Groq `openai/gpt-oss-120b` completed Q1 turns on 4 Dec — the judge's
structured-output call is model-dependent too (same #6 shape, new
phase), so the video retry may want Groq 120b once its quota resets.
Until the spin cap lands, the 6 Dec 07:30 video retry can still burn a
whole turn on one question.

### 16. The spin cap works — but the closure judge on DeepSeek fails Q1 reliably, and it is now the blocker

**Threshold evidence (5 Dec, `tool.call.requested` events in the
session DB):** the good Q1 turn (`demo-q1fix`, full answer written,
died only at the closure gate) used exactly 8 docs calls (3
`search_docs` + 5 `fetch_doc`, 5 distinct pages); the spin turn
(`demo-q1fix2-r1`) used 34 (21 new searches, 10 distinct pages); the
10:42 budget-death turn used 22 (10 search + 12 fetch). So the cap is
8 docs calls per turn — it preserves a good turn exactly and cuts a
spin at less than a quarter of its length. A page-count cap would NOT
work: the good turn fetched 5 distinct pages, so "3+ pages" would break
good turns. `check_version` / `check_config` / `draft_issue` are not
exploration and are not counted.

**Fix applied 5 Dec (code + tests, 68/68 green):**
(a) `DOCS_CALL_CAP = 8` in `minionhelp/agent.py`: a closure-local
counter in `make_tools` (fresh per agent build, so each CLI attempt
and retry gets a fresh cap); the 9th `search_docs` / `fetch_doc` call
returns a short constant nudge ("Docs-lookup cap reached... Answer now
from the pages and snippets you already have") instead of new
material, and is NOT logged to `CALL_LOG` (a nudge must never become
a citation quote). Turn history stops growing once the cap fires.
(b) One line in `MAIN_INSTRUCTIONS` step 1 tells the model about the
8-call budget up front so it spends the calls on the most relevant
pages first.

**Live verification (SandBase, funded key, 1 CLI run = 3 attempts,
fresh session `demo-q1cap`, --verify 1): Q1 did NOT pass.**
Attempt 1: 9 docs calls (cap fired on the 9th), 12 LLM calls, 57,486
tokens, full answer written — closure gate failed again → CLI retry.
Attempt 2: canned task-context clarify at entry (0 tool calls, 3 LLM
calls, 4,162 tokens) → CLI retry. Attempt 3: 8 docs calls (exactly at
the cap), 11 LLM calls, 57,723 tokens — ended with the closure notice
as raw text, `answer_from_markdown` correctly returned None, CLI exit
1, no answer. No budget-guard trip in any attempt (max ~58k tokens vs
the 200k cap; compare the 34-call spin at 183,649). The cap does its
job; it does not fix the judge.
**Open (not fixed):** the closure judge failed 3/3 on DeepSeek V4.1
Flash for Q1 in this run (5/5 counting round 1), while Groq
`openai/gpt-oss-120b` completed Q1 turns on 4 Dec. The judge's
structured-output call is model-dependent. There is no CLI-side fix
for the judge itself — its prompt and call live in the SDK; MinionHelp
can only retry the turn (already does, 3 attempts) or switch models.
Next step: try Groq 120b at the 6 Dec 07:30 video retry (quota resets
07:00 WIB). Q2 was not run — it is conditioned on Q1 passing.

### 17. The canned clarify is the SDK asking to be answered, not a coin flip — answer it in-session

**Repro:** 6 Dec 07:30 video retry (Groq 120b, fresh session
`demo-q1g`, quota fresh): Q1 hit the canned task-context clarify on
attempts 1 and 2, attempt 3 killed mid-turn per plan. Same shape on
DeepSeek 5 Dec (3/3 clarify/closure failures). The CLI's old response
was a fresh-session retry — which discards the stored clarify context
and re-rolls the same entry dice.

**Root cause (read in the SDK, openminion 0.1.25):** the clarify comes
from `modules/brain/loop/context/task_entry.py` — `resolve_entry_task_update`
raises `ValueError` when the model's first response carries no valid
`task_update`, and the brain returns the clarify decision ("I could not
safely update the task conditions. Please restate the current task and
its required conditions."). `sync_llm_clarify_context_from_decision`
(`modules/brain/loop/clarify.py`) then stores a `ClarifyContext`
(original input + clarify question) in `state.pending_llm_clarify_context`,
and `clarification_followup_goal` composes the next turn as "Original
request / Clarification question / Clarification answer" — the SDK is
designed for the user to answer the clarify in the SAME session.
`Agent.run_stream` is re-entrant (one `_run_once` per call) and the
`AgentOutputValidationError` is raised in the API layer AFTER
`runtime.run_turn` returned, so the runtime turn (and its stored
clarify context) already completed. One caveat, not yet proven live:
`process_user_input` clears the pending context on a fresh turn unless
the run ended in `WAITING_USER` status — if the clarify run did not
end waiting, the restatement is treated as a fresh turn, which still
restates the task explicitly and is no worse than a fresh-session retry.

**Fix (CLI, 6 Dec):** on a canned clarify, `cmd_ask` now sends one
follow-up turn in the SAME session with `build_clarify_restatement`
(the question verbatim + required conditions: plain-language docs
answer, every claim cited with URL + exact quote, final answer one
JSON Answer object). Only if the restatement clarifies again does the
CLI fall back to a fresh session. 4 new tests (72 total, all passing):
restatement quotes the question verbatim; a fake agent that clarifies
once then answers is answered in-session (1 agent, 2 turns, exit 0);
a fake that clarifies twice moves to a fresh session; clarify
everywhere still fails cleanly (exit 1). The closure gate (#15/#16) is
a separate failure mode and is NOT fixed by this.

**Feedback:** the SDK's clarify flow works as designed for a human
typing the restatement, but nothing in the docs or the `Agent` API
tells a programmatic caller that a follow-up turn in the same session
is the intended recovery — the natural reading of a validation error is
"the turn is dead, start over". A note in the `AgentOutputValidationError`
docs (or a `clarify_context` field on the error) would save builders
the fresh-session retry loop.

## Model benchmark (docs question, same question, `--verify 1`)

| Model (provider) | Result | Wall time |
| --- | --- | --- |
| `openai/gpt-oss-120b` (Groq) | simple turn OK (68s, typed JSON valid). Docs turn: attempt 1 canned clarify → auto-retry → markdown answer → fallback rebuilt with genuine citations, exit 0. Answer hallucinated config details (see #9). | ~68s simple; ~9 min docs (retry + verify) |
| `qwen/qwen3.8-27b` (Groq) | docs turn reached the approval gate, then failed when the gate was denied on EOF (fixed since: Handoff delegates auto-approve). Second run: canned clarify. | ~4m30s |
| `openai/gpt-oss-20b` (Groq) | docs turn **timed out at 300s** (brain clock, since raised); later 413s on per-minute tokens and 400s ("Tool choice is none, but model called a tool") — not viable for brain turns | 300s+ |
| `nvidia/nemotron-3-ultra-550b-a55b:free` (OpenRouter) | good markdown answer, **not JSON** — validation failed, twice | ~4 min |
| `deepseek/deepseek-v4.1-flash:free` (SandBase) | simple turn OK, exit 0, correct answer + 3 genuine citations, markdown fallback (not JSON). Handoff delegate auto-approved correctly. | ~4m15s |

Turns are slow because the brain makes several LLM calls per turn
(entry, freshness, plan, act, judge, reflect) plus tool calls. Demo
model: `deepseek/deepseek-v4.1-flash:free` on SandBase (wired 4 Dec
after Groq's daily budgets ran out; see #12).

## Known-issue repro results (0.1.25)

Probes live in `minionhelp/probes.py`; run with
`python minionhelp.py probe`. Live run on 2026-12-04, Groq
`qwen/qwen3.8-27b` (the only tool-capable model with quota left that day):

| Issue | Verdict | Evidence |
| --- | --- | --- |
| #773 telemetry reports 0 tokens | **NOT reproduced** | `What is 2+2?` → valid typed JSON `{"answer":"4",...}`; metadata reports input_tokens=8581, output_tokens=252, llm_calls=3, duration 17.7s. Real usage is reported. |
| #804 >12k-char message returns canned response | **Undecided** (provider limit) | The 26,454-char message + brain context hit Groq HTTP 413 "Request too large for model qwen/qwen3.8-27b" before any model decision. The SDK's canned response was never reached, so the issue could not be tested on this model. |
| #852 approval_callback exceptions swallowed | **Undecided** (turn failed first) | The probe's agent has `output_type=Answer`; the turn returned the canned task-context clarify, which failed validation — and that `AgentOutputValidationError` propagated loudly to the caller (the probe caught it as an exception). So validation errors are NOT swallowed. Whether an approval-callback exception is swallowed could not be determined: the brain failed at task-context entry before the approval could fire. |
| #853 output_type schema not shown to model | **Reproduced in practice** (isolated probe 413'd) | The isolated probe hit the same Groq 413. But the ask runs demonstrate the symptom repeatedly: on long docs turns every model tested returned markdown instead of the Answer JSON (Nemotron twice, 120b twice, qwen once), while the same models return valid typed JSON on short questions (#773 above). The schema is not shown to the model; compliance is model- and length-dependent. |
| #774 Handoff cannot bound/approve the delegated run | **Observed** (API gap confirmed) | The delegated turn completed, but the reply was a policy confirmation ("Policy confirmation required. slow_peer. Risk: write. Side effects: local. Reversibility: unknown. Reason: UNKNOWN_REVERSIBILITY. Choices: allow_once, ..."). The Handoff API exposes no `timeout_seconds` or `approval_callback` parameter — the bound can only be set on the outer run, and the delegation itself can pause for a policy decision the operator must answer. |

## What worked well (worth keeping)

- The quickstart's `app.py` is genuinely runnable end to end once the
  config exists — the smallest path from zero to a tool call is real.
- Typed output (`output_type`) and the `thread_id` approval-resume flow
  work as documented.
- `run_stream` progress events make long model turns feel alive — the CLI
  prints a dot per event while the model works.
- The provider catalog (`openminion setup --list-providers`) is accurate
  about endpoints, credential env names, and recommended models — except
  for finding #2 above.
