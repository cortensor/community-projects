# OpenMinion SDK findings log (Cortensor Hackathon #5)

Environment: macOS 26.5 (Darwin 25.5), CPython 3.12.14 (uv venv), openminion 0.1.27 from PyPI,
provider preset `gemini` (OpenAI-compatible endpoint), isolated `OPENMINION_HOME`.

Status legend: **NEW** (no match in issue titles or bodies), **REPRO** (already filed, reproduced here),
**NOTE** (provider or environment behavior, not an SDK bug).

| ID | Status | Area | One line | Issue |
|---|---|---|---|---|
| F01 | REPRO | api/metadata | `AgentRunResult.metadata["model"]` is `brain-orchestrator`, never the provider model | #1143 |
| F02 | REPRO | api/text | `result.text` starts with `openminion: ` | #1022, #567 |
| F03 | REPRO | brain/cost | one-line hello turn: 2 LLM calls (entry + reflect), 13,048 input tokens | #1074, #777 |
| F05 | **NEW, confirmed** | tools/fetch | `web.fetch` (core-http) ignores `<meta charset>` and decodes unlabeled legacy HTML as UTF-8 with `errors="replace"`: every accented character of a Brazilian federal law becomes U+FFFD | [#1247](https://github.com/openminion/openminion/issues/1247), confirmed by the maintainer on `dev` about 1 h after filing and kept high priority. Our first fix on [`lavinialencar/openminion@fix/1247-html-meta-charset`](https://github.com/lavinialencar/openminion/tree/fix/1247-html-meta-charset) (WHATWG label table + meta prescan, 26 new tests) was judged a larger compatibility change than the bug and is paused; a narrower meta-only option was proposed on 18 Dec. No upstream PR until the scope is approved |
| F06 | REPRO | tools/fetch | `web.fetch` hands the model a 1,217-char preview of a 62,000-char page; `TRUNCATED_PREVIEW` sits in `data.warnings`, `content` has no marker | #790 |
| F07 | NEW? | brain/freshness | a law-status question gets an exact-date obligation, but a `@tool` returning a plain `str` (the shape of the SDK's own `tool_agent.py` example) can never satisfy it: `_contains_dated_evidence` only accepts dict keys like `retrieved_at`; reply is "Missing exact-date evidence" although the tool text holds "28 de junho de 2024" | related #1227 (JSON strings only) |
| F08 | REPRO+ | approval/closure | approval via waiting thread (`agent.run("yes", thread_id=...)`): the WRITE tool runs and the file is written, but the reply is `State machine error: RUNTIME_ERROR: judge memory use requires a closing final answer`, `tool_loop_termination_reason=tool_no_success`; an app that trusts the reply retries a non-idempotent write | root cause #1119; this consequence is not in #1119 |
| F09 | REPRO | brain/task-conditions | "Remember: <fact>" returns the canned "I could not safely update the task conditions" on the lite model, on both write and read turns | #870, #895, #1129 |
| F10 | NOTE | cost | one forced read-only tool call = 5 LLM calls, 11,752 input tokens; one approved write = 6 calls, 14,599 tokens | #777 |
| F04 | NOTE | setup/gemini | preset model `gemini-3.6-flash` exists and answers, but took 51 s for "say hi" via raw curl; `gemini-3.8-flash` 8 s, `gemini-3.5-flash-lite` 1 s | comment on #1032 |
| F11 | **NEW, confirmed** | policy/confirmation | the reply to a policy confirmation is matched exactly against an English-only list; "sim", "sí", "oui", and even "ok", "approve", "yes please" are `unclear`, and the `unclear` branch sets `pending_confirmation_command = None`: the pending write is dropped silently and the reply becomes a new task (canned task-conditions refusal). "yes" on the same flow writes the file | [#1248](https://github.com/openminion/openminion/issues/1248), maintainer confirmed that `sim`, `ok` and `approve` clear the pending command; owner `services/brain/post_execution/reset.py`. Our first proposal had an ordering gap the maintainer pointed out; the design is still under discussion, no code |
| F13 | NOTE | api/metadata | `AgentRunResult.metadata` counters (`tool_calls_count`, `llm_calls_count`) come back as strings (`"0"`), so `not md["tool_calls_count"]` is always False; lexwatch's retry logic silently never ran in run 3 until it cast with `int()`. Seen in 35 logged results; the values are built with `str(...)` in `services/agent/execution/flow.py` (lines 116, 180, 322) | related #1095 (asks for typed tool-activity fields on `AgentRunResult`); not filed separately to avoid a duplicate |
| F12 | NEGATIVE | brain/task-conditions | hypothesis "Portuguese input triggers the task-conditions refusal more often" tested with 4 to 5 trials per language (en, pt, es): refusal hit every language (en 2 of 5, pt 1 of 4, es 1 of 4). Not language-linked; not filed | covered by #870/#895/#1129 |
| F14 | NOTE | daemon/cron | `openminion daemon start` declared the daemon unhealthy and stopped it: the first `/v1/health` call took 9,275 ms (logged as a slow request with status 200), the client had already given up (`BrokenPipeError`). Scheduled tasks stay `queued` without the daemon; `cron run` returns `ok` with state `queued` and no warning, while `cron create` does print one | not filed |

## F01 to F03: repro (sdk-findings/probes/p01_hello.py)

```
with Agent(instructions="Answer in one short sentence.", session_id="probe-hello") as a:
    r = a.run("Say hello and name the model you are.")
```

Actual (openminion 0.1.27, gemini-3.6-flash):
- `r.text == "openminion: Hello! I am OpenMinion."`
- `r.metadata["model"] == "brain-orchestrator"`, `provider == "openai"`
- `llm_calls_count == 2` (`entry: 1, reflect: 1`), `total_input_tokens_used == 13048`, `elapsed_ms == 58935`

## F04: provider latency, not SDK

Raw `curl` to `.../v1beta/openai/chat/completions`, body `{"model":"gemini-3.6-flash","messages":[{"role":"user","content":"say hi"}]}`:
51.5 s on the first try, timed out at 90 s on the second (with `reasoning_effort: low`).
Same request: `gemini-3.8-flash` 8.1 s, `gemini-3.5-flash-lite` 0.98 s, `gemini-2.5-flash` 404 "no longer available to new users".
`openminion doctor --check-turn` passed but took over 3 minutes.

## F05: web.fetch destroys accented text on legacy-encoded pages (NEW)

Where: `openminion/tools/fetch/providers/core_http.py::_decode_body` (same on `main` 77f0754b and `dev`).
It reads the charset only from the `Content-Type` header and falls back to `utf-8` with `errors="replace"`.
An HTML `<meta charset>` or `<meta http-equiv="Content-Type">` is never consulted, and there is no
fallback when the bytes are not valid UTF-8.

Live: `openminion tools run web.fetch --runtime-source inproc --json '{"url":"https://www.planalto.gov.br/ccivil_03/leis/l8245.htm"}'`
returns `"L8245 Presid\ufffdncia da Rep\ufffdblica ... Art. 1\ufffd A loca\ufffd\ufffdo de im\ufffdvel urbano"`
(server sends `Content-Type: text/html`, no charset, body is windows-1252; 104 distinct planalto.gov.br law URLs in our corpus behave the same).

Deterministic, offline: `sdk-findings/repros/f05_fetch_charset.py` (4 cases; only the header-labeled control passes).

Impact: the model cannot read or quote any accented word, `"Redação dada pela Lei"` never matches, and the
stored `extracted_text` artifact is corrupted for good (the replacement is lossy).
Fix status (18 Dec): not agreed yet. Two designs were rejected as too broad: a universal windows-1252
fallback, then a static WHATWG label table with a new scanner (it would change the codec of 38 labels Python
already knows and admit 71 it does not). The current proposal (`issues/f05-reply-4.md`) keeps explicit-header
decoding exactly as today and only reads `<meta charset>` / `http-equiv` in the first 1,024 bytes of `text/html`
with no header charset, from a closed list of seven labels, with a visible warning for unsupported ones.
Measured on our corpus, that fixes 6 of 104 planalto pages; the other 98 are fully unlabeled and need a
separate compatibility decision, which we stated but did not propose.

## Probe matrix, gemini-3.5-flash-lite, 2026-12-17 ~01h BRT (sdk-findings/probes/matrix.py)

| Block | Result | Secs |
|---|---|---|
| tool (forced READ_ONLY) | answered, 1 tool call, 5 LLM calls | 11.7 |
| typed (`output_type=LawStatus`) | `AgentOutputValidationError`: reply was the freshness refusal, prefixed `openminion: ` | 7.5 |
| approve_deny (callback False) | callback called once, file not written, "Confirmation denied" | 12.4 |
| approve_allow (callback True) | callback called once, file written | 14.6 |
| approve_pause, then "yes" on thread | paused correctly; after "yes" the file is written but the reply is RUNTIME_ERROR (F08) | 10.9 |
| mem_write / mem_read | canned task-conditions reply both times (F09) | 6.3 / 8.6 |
| subagent with tool | tool ran, reply is the freshness refusal (F07) | 19.1 |

The 3.6 and 3.8 flash models returned HTTP 503 "high demand" and 429 in the same hour. The SDK surfaced the
429 as `ProviderError: RATE_LIMITED` (correct) and the slow model as a 180 s `TurnTimeoutError`.


## F11: a confirmation answered in Portuguese drops the pending action (NEW, #1248)

Repro: `sdk-findings/probes/i18n_confirm.py sim` (live) and the offline `parse_confirmation_response` loop in the issue.
Root cause: `modules/policy/models.py:217` default token lists, and the `else:` branch at
`modules/brain/runner/tick/confirmation.py:363`, which clears the pending command on `unclear`
while the feasibility and continuation paths re-ask (`input_processing.py:64,136`).
Workaround for lexwatch: the interactive approval callback accepts `s`, `sim`, `y`, `yes`.

## F12: language does not drive the task-conditions refusal (negative result)

`sdk-findings/probes/i18n_trials.py` ran the same WRITE request in en, pt and es. The canned refusal appeared in all three,
at similar rates, and also on a later English-only re-run. Logged so nobody files it as an i18n bug.

### F12 data from production use (lexwatch run 1, 17 Dec)

The lexwatch agent reviewed 20 real flags, one fresh session each, with prompts written in English. **10 of the 20 runs**
ended with the canned "I could not safely update the task conditions" text after 3 LLM calls and 0 tool calls.
One run ended in a provider error. That makes the refusal the main reliability cost for an unattended agent.
lexwatch now retries the run in a fresh session (`--retries`, default 2). Run 2 reports how many retries this takes.
Raw data: `out/review_1797512631.json`.
