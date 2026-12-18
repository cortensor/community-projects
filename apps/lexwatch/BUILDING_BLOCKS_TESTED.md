# Building Blocks Tested

`openminion==0.1.27` from PyPI, CPython 3.12.14, macOS 26.5. Models: Gemini through OpenMinion's `gemini` provider (OpenAI-compatible endpoint), mostly `gemini-3.5-flash-lite`. Finding IDs (F01 to F13) point to [`sdk-findings/FINDINGS.md`](sdk-findings/FINDINGS.md).

The hackathon names ten blocks. We split them three ways: what lexwatch runs in production, what we only probed with small scripts, and what we did not test.

## Used by lexwatch

| Block | How lexwatch uses it | Worked | Did not work |
|---|---|---|---|
| Agent execution | `Agent(name, model, instructions, tools, session_id)`, `agent.run(msg, timeout_seconds=240, approval_callback=...)`, one run per flag | 20 flags reviewed end to end; `out/review_*.json` | 10 of 20 runs in the first pass ended in the canned "could not safely update the task conditions" before any tool call (F12). `result.text` starts with `openminion: ` (F02). `metadata["model"]` is `brain-orchestrator` (F01) |
| Tools | three `@tool`s: `amendment_context` and `amending_act` (`READ_ONLY`, idempotent), `queue_review` (`WRITE_SAFE`, not idempotent) | the model called them in order and passed exact ids; the tool-side guards caught a typo'd id and a verdict without evidence | a tool that returns plain `str`, the shape of the SDK's own example, can never satisfy the freshness gate, so lexwatch returns dicts with `retrieved_at` (F07) |
| Permissions | `queue_review` is `WRITE_SAFE`, so every write goes through `approval_callback`; the callback prints the verdict and accepts `y` / `sim` | the callback ran once per write; deny left the queue untouched | the built-in confirmation path drops the pending write when the answer is `sim`, `ok` or `approve` (F11, [#1248](https://github.com/openminion/openminion/issues/1248)); lexwatch avoids it by using the callback |
| Sessions | a fresh `session_id` per flag and per retry, so a refusal does not carry into the next attempt | a fresh session usually got past the refusal: run 2 needed retries on 9 of 20 flags | none specific to sessions |
| Models | `openminion setup --provider gemini --model ...`, `--model` passed through to `Agent` | `ProviderError: RATE_LIMITED` is typed, so the runner stops retrying on 429 | `gemini-3.6-flash` took 51 s for "say hi" (provider, F04); `gemini-3.8-flash` and Gemma 4 returned 503 "high demand" on 17 Dec |
| Diagnostics | run metadata (`llm_calls_count`, `tool_calls_count`, `total_input_tokens_used`, `tool_loop_termination_reason`) drives the retry decision and the cost numbers | the fields are there on every run | the counters are strings (`"0"`), so `not md["tool_calls_count"]` is always False and our retry silently never ran in run 3 (F13). `openminion doctor --check-turn` passed but took over 3 minutes |

## Probed only (scripts in `sdk-findings/probes/`)

| Block | Probe | Result |
|---|---|---|
| Typed output | `matrix.py typed`, `output_type=LawStatus` | `AgentOutputValidationError`: the reply was the freshness refusal with the `openminion: ` prefix |
| Permissions, paused approval | `matrix.py approve_pause`, then `agent.run("yes", thread_id=...)` | the file is written, but the reply is `RUNTIME_ERROR: judge memory use requires a closing final answer` (F08), so an app that trusts the reply may retry a non-idempotent write |
| Permissions, non-English answer | `i18n_confirm.py sim` | pending write dropped, reply treated as a new task (F11) |
| Memory | `matrix.py mem_write`, `matrix.py mem_read` | canned task-conditions reply on both turns (F09) |
| Delegation | `matrix.py subagent` | the subagent's tool ran; the reply was the freshness refusal (F07) |
| Built-in tools | `openminion tools run web.fetch` on planalto.gov.br; offline repro `repros/f05_fetch_charset.py` | every accented character becomes U+FFFD (F05, [#1247](https://github.com/openminion/openminion/issues/1247)); a 62,000-char page reaches the model as a 1,217-char preview with the truncation note only in `data.warnings` (F06) |
| Agent execution, cost | `p01_hello.py`, `matrix.py tool` | one-line hello: 2 LLM calls, 13,048 input tokens; one read-only tool call: 5 LLM calls, 11,752 tokens (F03, F10) |
| Language and refusals | `i18n_trials.py` (same request in en, pt, es) | the refusal hit all three languages at similar rates; not language-linked (F12, negative result) |
| Tasks and cron | `openminion cron create --cron "0 9 * * *" --tz America/Sao_Paulo`, then `show`, `resume`, `run --job-id`, `pause`; log in `sdk-findings/probes/cron.log` | create, show, resume and pause work, and the next run time is right (09:04 BRT with the 5-minute stagger). `run` only queues: execution needs the daemon, and `openminion daemon start` gave up on this Mac because the first `/v1/health` answer took 9.3 s (F14), so no scheduled run executed. Pausing cancels the queued run. `run` takes `--job-id` while `show`, `resume` and `pause` take the id as a positional argument |

## Not tested

| Block | Why |
|---|---|
| Skills | lexwatch has no reusable skill to package yet |
| Cortensor Portal | not run yet; the account is self-serve at portal.cortensor.network and is the next step |
| Gemma 4 | requests returned 503 (high demand) on 17 Dec. Retried on 18 Dec around 14h BRT through the same Gemini endpoint: `gemma-4-26b-a4b-it` returned 503, `gemma-4-31b-it` timed out after 60 s on a one-word prompt |

## Our fix attempt

F05 has a first fix on [`lavinialencar/openminion@fix/1247-html-meta-charset`](https://github.com/lavinialencar/openminion/tree/fix/1247-html-meta-charset): a static WHATWG label table and a `<meta>` prescan in `core_http`, 26 new tests, all 102 fetch tests passing. The maintainer judged it a larger compatibility change than the bug and paused it. A narrower meta-only option is proposed on #1247; no upstream PR until that scope is approved.
