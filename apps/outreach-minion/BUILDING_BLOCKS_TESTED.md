# Building Blocks Tested — Outreach Minion (OpenMinion 0.1.25)

Tested 2026-12-06/07 with a real model (Groq) and the offline tool path.
All findings below were reproduced at least once; anything marked
"not yet tested" is honestly untested, not assumed.

## What we used

| Building block | Result |
| --- | --- |
| `@tool` decorator + `dangerous` / `idempotent` metadata | Works as documented. `save_approved_draft` is `dangerous=True` and only runs after human approval; `research_business` and `draft_cold_email` are `idempotent=True`. Note: when an `approval_callback` is passed to `Agent.run`, the runtime routes **every** tool call through it, not only dangerous ones (verified: approval was requested for the idempotent research call too). Good for demos; noisy for long runs. |
| `Agent(instructions, tools, forced_tools)` + `Agent.run` | Works. `forced_tools=["research_business", "draft_cold_email", "save_approved_draft"]` restricts the entry call to those tools + `clarify`. This is load-bearing here (see bug 2 below): without it the entry request is 9,102 tokens. |
| Multi-step tool calling in one session | Research output (JSON) feeds the draft tool; draft output feeds the save tool. Verified end-to-end in the offline path (demo.py) and in the live model run (see demo video + run log). |
| Model provider switching (Groq) | OpenMinion ships a native Groq provider (`providers.groq`, base URL `https://api.groq.com/openai/v1`). Provider is selected by config + `RunProfileOverrides(provider="groq")`; the key comes from the `GROQ_API_KEY` env var. Models tried on this key: `openai/gpt-oss-20b`, `openai/gpt-oss-120b`, `qwen/qwen3.8-27b`. |
| Sessions / memory / delegation / skills | Not used by this project and not tested. The run is a single turn; no claim is made about them. |

## Bugs and rough edges found

### 1. httpx 0.29 cannot parse this sandbox's NO_PROXY (InvalidURL)
`NO_PROXY` here contains bracketed IPv6 entries (`[::1]`, `[fd8b:...]`).
httpx 0.29's `get_environment_proxies()` turns `[::1]` into the mount
`all://*[::1]`, which fails URL parsing with
`InvalidURL: Invalid port: ':1]'` — before any request is sent.
Reproduced with plain httpx (no OpenMinion involved). Workaround used in
`run_model.py`: clear `no_proxy`/`NO_PROXY` in-process before any httpx
client is built; the egress proxy vars stay untouched.
Impact: any httpx-based client in an environment with bracketed-IPv6
NO_PROXY entries hits this. Suggest httpx (or the SDK's transport) skip
entries that are already bracketed instead of wrapping them again.

### 2. Default entry context exceeds Groq free-tier TPM (9,102 > 8,000)
A trivial `Agent.run` ("Reply with exactly OK") sends 9,102 tokens on the
first call: ~3,470 tokens of entry system prompt (task-update contract,
inactive-tool directory of ~100 built-in tools, active-state JSON, style
overrides) + ~5,200 tokens of control-tool schemas (`plan` alone is
~6,000 chars of JSON schema). Groq's free tier caps every model on this
key at 7,000–8,000 TPM (measured: gpt-oss-20b 8,000; gpt-oss-120b 8,000;
qwen3.8-27b 7,000 ITPM), so the default request is rejected with HTTP 413
before the model ever sees it. Workaround: `forced_tools` (see above)
drops the request to ~3,000 tokens. Suggest a "minimal entry context"
mode for small-model / free-tier builders, or a documented token budget
for the entry call.

### 3. gpt-oss harmony channels leak into hybrid tool-call names
With `tool_call_strategy="hybrid"`, gpt-oss-20b's second tool call came
back named `draft_cold_email<|channel|>commentary` — the model's harmony
`<|channel|>commentary` marker glued onto the tool name. Groq's
server-side validation rejected the next request with HTTP 400
("attempted to call tool ... which was not in request.tools").
The first call (`research_business`, correct args) worked fine, so this
is specific to multi-turn hybrid parsing with gpt-oss models.
Workaround tried: `tool_call_strategy="native"` — but see bug 4.
Suggest stripping harmony channel markers before tool-name validation,
or documenting that gpt-oss models need native strategy.

### 4. Native strategy + forced_tools fails the task-update contract
With `tool_call_strategy="native"` and only forced tools available, the
run fails closed with: "I could not safely update the task conditions.
Please restate the current task and its required conditions." The entry
system prompt requires exactly one `task_update` in the entry response,
but none of the available tools accepts one, so the model cannot satisfy
the contract. No tool was called. This looks like the task-tracking
contract assuming the control tools are always present; when they are
filtered out by `forced_tools`, the contract becomes unsatisfiable.
Workaround: use hybrid strategy (bug 3) or a model without harmony
channels (qwen). Suggest making the task-update requirement conditional
on a task_update-capable tool being present.

### 5. Entry task-update contract is a coin flip (hybrid + forced_tools)
Across 22 real-model runs on 2026-12-06/07 (qwen3.8-27b, gpt-oss-20b,
gpt-oss-120b; identical prompt, fresh home each time), the entry call
failed closed 14 times with "I could not safely update the task
conditions" and passed 8 times — a ~36% pass rate. The entry system prompt requires exactly
one `task_update` sidecar on the first tool call; the model includes a
valid one only about half the time. An explicit user-prompt instruction
("attach a task_update field with operation start, expected_revision 0,
and this exact user_quote") did NOT fix it. Reproduction: same config,
same prompt, run repeatedly; ~40-60% of runs die at entry in ~20-50 s
with `brain.task_context.rejected` (`invalid_or_missing_update`) and no
tool call. Suggest: if no task context exists yet, auto-create it from
the user input instead of failing closed, or make the entry LLM retry
once with a nudge to include the sidecar.
Update 2026-12-07 11:22 retry: two more entry passes (gpt-oss-20b,
runs 2 and 3, same prompt, fresh home each time) bring the tally to
10 passes out of 24 real attempts. Run 1 of that round does not count:
it died on a harness bug (the `yes` pipe answers "y", not "yes", so the
approval callback denied the first tool call) before any model work.

### 6. Groq free-tier TPD is a second, harder wall (200,000/day)
After the TPM fix (forced_tools + 45 s pacing between approvals), the
binding constraint became tokens per DAY: gpt-oss-20b's free tier is
200,000 TPD on this key. A full run needs ~20,000 tokens (reflect ~2k +
entry ~4k + three act calls ~4.4-6k each as history grows + closure
judge ~1k), so ~10 runs exhaust the day. Observed: "Rate limit reached
... on tokens per day (TPD): Limit 200000, Used 199984, Requested 4170.
Please try again in 29m54s." Suggest the SDK surface a running token
total per run so builders can see the budget burn before it stops them.

### 7. Closure-gate judge fails closed on gpt-oss harmony formatting
In the run that got furthest (research + draft both approved), the turn
died AFTER the draft approval in `brain.closure_gate`: the judge LLM call
returned tool-call JSON Groq could not parse
("PROVIDER_ERROR: groq request failed with HTTP 400: Failed to parse
tool call arguments as JSON"), `brain.closure_gate.invalid_structured_output`
-> `brain.fail_closed.judge_invalid_output` -> turn marked unverified
and stopped, before `save_approved_draft` ran. Same harmony-marker
family as bug 3, but in the judge phase, where there is no retry.
Request ID: req_01m9684yqeeqas225hm8cah4m3 (see also the TPM
rate-limit on the same run). Suggest: retry the judge call once, or fall
back to a non-structured completion judgment when parsing fails.

### 8. allam-2-7b does not support tool calling on Groq
`groq request failed with HTTP 400: 'tool calling' is not supported
with this model` — fails at the first decide call, before any tool runs.
Not an OpenMinion bug, but worth documenting for builders picking a
free-tier model: the smallest Groq models cannot drive tools at all.

### 9. The model must re-type the draft JSON to save it — and breaks it
`save_approved_draft` takes the draft as a JSON string, and the model
has to copy `draft_cold_email`'s return value back verbatim. In the
best run (qwen3.8-27b, run ddec6f68abb64c8180cac187e059a89a) the model
re-typed it twice and broke the escaping both times; both save calls
failed with `JSONDecodeError` ("Tool execution failed") even though the
draft itself was valid (191 words, zero hard-rule problems). The
draft's own tool output was recoverable from the session event log, so
the file exists — but only because the content was captured outside the
agent loop. Suggest: let tools pass structured values by reference
(the draft tool could return an ID the save tool accepts), or have the
SDK re-serialize tool outputs for the model instead of asking it to
re-type a 1,300-character escaped JSON string.
Update 2026-12-07: a verbatim-copy instruction was added to the
run prompt ("pass draft_json EXACTLY as draft_cold_email returned it —
copy character for character, do NOT re-type") and the save target was
moved to a new file (`dreamboat-salon-model-draft-2.md`) so the
recovered draft is never overwritten. Not yet tested at the save step:
no run since the patch has reached `save_approved_draft`.

### 10. qwen's 7,000 ITPM cap breaks late in a run (7,078 requested)
Same best run, right after the second failed save: the decide-phase LLM
call requested 7,078 input tokens against qwen3.8-27b's 7,000 ITPM cap
(HTTP 413, request ID req_01m96b3d4zejzr5smxhs38q2r4). History grows with
every tool call — two big failed save attempts pushed the context over
the cap. A clean run (save on the first try) would stay under it. The
lesson is the same as bug 6: on free tiers the context budget is a
hard wall, and failed attempts make the next call more likely to fail.

### 11. Closure judge can also fail as "unavailable" (not just a 400)
New failure mode, 2026-12-07 run 2 (gpt-oss-20b, run_id
f22f0c27600f428eb6453a9f7e5ace0c): entry passed, research and draft both
approved, then the turn stopped with "[act] closure judgment
unavailable; turn marked unverified and stopped. Inspect the closure
judge before retrying". Unlike bug 7 (judge returned unparseable JSON,
HTTP 400), here the judge call itself was unavailable — no save was
attempted, and the draft text was NOT recoverable: the interactive log
only records approval lines, and the run's home directory held no
session files. Two distinct judge failure modes now, both fatal to the
run, neither retried. Suggest: retry the judge call once on any
failure, and keep tool outputs in a durable session log the builder
can read.

### 12. Groq TPD does NOT reset at UTC midnight / 08:00 Beijing
Assumption from the first round (TPD resets at UTC midnight, i.e.
08:00 CST) is wrong. On 2026-12-07 at 11:34 CST (03:34 UTC),
gpt-oss-20b reported "Limit 200000, Used 197186, Requested 7177.
Please try again in 31m24.816s" — even though the previous day's burn
(199,984 tokens) happened entirely on 6 Dec UTC and this morning's
three runs used only ~35,000 tokens. The window is rolling, or resets
later than UTC midnight; either way a builder cannot count on a fresh
200,000 at 08:00 Beijing. The "try again in ~31 min" estimate only
frees the requested tokens, not a full run's ~20,000 — a retry right
after the window may die mid-run on TPD again. Request ID:
req_01m9792505e9prkpkx6nyadxxj (run 3, 2026-12-07). Suggest the SDK
surface a running token total per run (same ask as bug 6), and
document that Groq's TPD window is not a calendar day.

## Environment
- Python 3.12.3, OpenMinion 0.1.25 (pip), Ubuntu VM
- Groq free tier (organization `on_demand` service tier), key via env var
- System pip is blocked by the Debian `typing_extensions` package, so the
  README uses a venv (`python3 -m venv /tmp/cortensor-venv`)
