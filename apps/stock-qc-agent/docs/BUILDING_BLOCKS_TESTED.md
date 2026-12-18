# Building Blocks Tested

| Block | Used | Result |
| --- | --- | --- |
| Python SDK `Agent` (config, instructions, `model` override) | Yes — `stock_qc/agent.py` | Works. Agent builds offline, tools register, config loads from `config/agents.json`. |
| `@tool` decorator + `forced_tools` | Yes — `inspect_image` forced first | Works. The forced first call fires before any model judgement, so verdicts are evidence-based. |
| Built-in `openrouter` provider (`OPENROUTER_API_KEY` env) | Yes | Works with free models. The free catalog changes over time and individual models get upstream-rate-limited; the runner keeps a fallback list and refreshes it from the live catalog. |
| Sessions (`session_id="demo-<run>-<image>"`) | Yes | Per-image sessions work. Reusing the same session id across runs made the SDK refuse a turn ("could not safely update the task conditions"), so ids are unique per run. |
| `Agent.run(..., timeout_seconds=180, approval_callback=...)` + result `.text` | Yes | Works. The approval callback is required for scripted runs (bug #4). Verdict parsed from the reply JSON block. |
| CLI (`openminion setup`, `doctor`) | No | Not needed; the SDK path covers setup via `config/agents.json`. |
| Portal / Gemma4 | No | Optional for qualification; no access during the build. |
| Delegation / handoffs / memory / skills | No | Out of scope for this small agent by design. |

## Bugs / rough edges found

### 1. Provider calls fail on a default `NO_PROXY` with bracketed IPv6 (httpx `InvalidURL`)
- **Repro:** any `httpx.get("https://openrouter.ai/api/v1/models")` with a
  `NO_PROXY` containing bracketed IPv6 entries such as
  `[fd8b:4f84:7d32:99::1]` fails with `InvalidURL: Invalid port: ':1]'`.
  With `NO_PROXY=localhost,127.0.0.1,::1` the identical call returns 200.
- **Expected:** the provider client ignores (or correctly parses) bracketed
  IPv6 literals in `NO_PROXY`.
- **Actual:** the whole provider call dies before any network I/O,
  surfacing as `ProviderError: PROVIDER_ERROR` with no actionable message.
- **Workaround here:** `run_demo.py` strips bracketed entries from
  `NO_PROXY`/`no_proxy` in-process before creating the Agent.
- **Scope:** the defect is in httpx's proxy-env parsing, inherited by
  OpenMinion's provider client. Candidate fix: the SDK could sanitise
  `NO_PROXY` (or set `trust_env=False` with explicit proxy config) when
  building its httpx client.

### 2. Non-interactive runs stall on the write-tool confirmation gate
- **Repro (live demo run, 2026-12-06):** on images the agent judged PASS,
  the turn stopped at `Policy confirmation required / write_metadata /
  ENFORCE_SAFE_CONFIRM` and never emitted a verdict — there is no human
  in a scripted run to answer yes/no.
- **Expected:** a documented non-interactive path for demos.
- **Actual:** the turn ends with only the confirmation prompt as its reply.
- **Fix here:** pass `approval_callback` to `Agent.run` (documented SDK
  parameter) auto-allowing the demo's only write, `write_metadata`
  (local JSON, reversible). Proven live in later runs.

### 3. Closure judge fails under free-tier rate limiting → turn unverified
- **Repro:** on several images across runs the reply was
  `closure judgment unavailable; turn marked unverified and stopped`.
  The SDK's post-turn closure judge is itself an LLM call, and it dies
  when the free tier is throttled. No config flag disables it; it is
  hard-wired in the runner.
- **Workaround here:** 45 s pause between images, 180 s turn timeout,
  model fallback order refreshed from the live free catalog.
- **Scope:** a judge that needs its own model call is a real cost on a
  free tier; builders demoing on free models should space calls and
  expect occasional unverified turns. A config option to skip or soften
  the judge for demos would help.

### 4. Free-model availability churns; quota is the real budget
- **Repro:** 2026-12-06 run #2: all 5 images ERROR — OpenRouter free daily
  quota exhausted (50 requests/day without credits). 2026-12-07 runs
  #3–#4 burned the same allowance between them. 2026-12-18: the previous
  first-choice model timed out at 180 s and both Gemma-4 free variants
  were upstream-rate-limited on the first image; the fallback list was
  refreshed from the live catalog (GLM / Nemotron free variants first).
- **Rule adopted:** at most one full 5-image demo run per day on the free
  tier, run right after the daily reset, before other free-model use.

### 5. Verdict format drift
- **Repro:** one PASS wrapped its verdict in `<verdict>{...}</verdict>`
  XML instead of the instructed ```json block; another reply was cut off
  at the 2048 `max_tokens` limit before the verdict block.
- **Fix here:** parser accepts both shapes; `max_tokens` raised to 4096;
  instructions cap the per-rule analysis at one short line and forbid
  XML wrapping.

### 6. Instruction gaps cause confident misjudgement
- **Repro:** a sharp image (centre Laplacian 445, empty-centre 0.375) was
  failed for "no hero subject" (citing a broken contour heuristic) and
  for source resolution below 4 MP — both wrong: the contour heuristic
  returns 0 on every image, and sources are upscaled before upload.
- **Fix here:** instructions forbid citing contour numbers (R5), state
  the upscale rule (R7), and require the JSON verdict block every turn.
  The same image then PASSed with metadata written — the full workflow
  (inspect → judge → write_metadata) proven end to end.

## Measurements preview (5 sample images)

b7-01 sharp centre (Lap 445) / empty 0.375; b7-04 soft centre (Lap 59.6) /
empty 0.703; b7-11 sharp (324) / 0.408; b7-19 sharp (257) / 0.295; b7-42
soft (74.5) / empty 0.757. Expected: PASS b7-01/b7-11/b7-19, REJECT
b7-04/b7-42 on rules R1+R4. See `demo-log.md` for the recorded verdicts.

### 7. Task-context preflight flake ends turns with a clarify question
- **Repro (2026-12-18):** several turns ended in ~27 s with
  `I could not safely update the task conditions. Please restate the
  current task and its required conditions.` and no verdict. Seen on
  Nemotron Ultra (OpenRouter free) and on Groq models (Qwen3.8-27B,
  GPT-OSS-120B) with identical instructions; other turns with the same
  prompt succeeded. Source: `brain/task_context.rejected`
  (`invalid_or_missing_update`) in the SDK's task-entry preflight - the
  model's structured `task_update` fails validation and the whole turn
  is replaced by the clarify question.
- **Fix here:** the runner detects that exact reply and retries the image
  with a fresh session (up to 3 attempts). The 2026-12-18 retry of
  b7-04 then produced a correct REJECT; b7-11/b7-42 retries hit the
  OpenRouter free-models-per-day quota instead.
- **Scope:** a builder-facing retry or a softer fallback (proceed without
  the task update) in the SDK would save every scripted demo from
  silently losing turns to this.

### 8. Recorded run 2026-12-18 (this submission's demo)
- 2 PASS with metadata written (b7-01: 49 Adobe / 25 Dreamstime keywords;
  b7-19), 1 correct REJECT (b7-04, empty-centre 0.703), 1 misjudged
  REJECT (b7-11, invented thresholds), 1 turn lost to the task-context
  flake + daily quota (b7-42). See `demo-log.md`.
- Model churn that morning: openrouter/free and GLM-5.3 free timed out
  at 180 s, Gemma-4 free variants were upstream-rate-limited, Nemotron
  Ultra free answered full turns in 66-142 s. Turn timeout raised to
  240 s; header-verdict parser fallback added after correct PASSes
  arrived without the JSON block.
