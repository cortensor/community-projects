# Findings — OpenMinion 0.1.24 (from building ChangeWatch)

Every finding below was observed on the stated version/environment, with a
minimal repro, expected vs actual behaviour, and impact. Findings are filed
as GitHub issues on openminion/openminion first (per the Hackathon #5 bonus
rules); issue links are added next to each entry as they are filed. Fix PRs
follow only after a maintainer confirms the fix is in scope.

Environment: openminion 0.1.24 (PyPI), Python 3.12.3, Linux x86_64,
Ollama 0.13.1, model qwen2.5:3b (local, CPU).

## F1 — `ollama pull` CLI stalls silently against a proxy; API pull works

- **Status:** environment-specific; recorded for reproducibility, may not be
  an SDK defect (Ollama is upstream of OpenMinion). Kept here because the
  SDK's documented local-model path (`ollama pull` then `openminion setup
  --provider ollama`) is what a new user follows.
- **Observed:** `ollama pull qwen2.5:3b` connected to the server and sat for
  ~5 minutes with zero bytes downloaded and no output; the same pull issued
  against the HTTP API (`POST /api/pull`) downloaded immediately in parallel
  chunks.
- **Impact:** a first-time user following the provider README concludes the
  local-model path is broken.

## F2 — Every provider call fails with `InvalidURL: Invalid port: ':1]'` when NO_PROXY contains a bare `::1`

- **Severity:** total breakage of the SDK on affected machines, with an error
  message that blames the provider.
- **Repro (minimal):**
  1. Use a machine whose `NO_PROXY` contains an unbracketed `::1` entry
     (this VM's `NO_PROXY` is
     `localhost,127.0.0.1,::1,[::1],198.19.0.1,...` — a shape produced by
     common container/CI images).
  2. Configure any provider, e.g. `openminion setup --provider ollama
     --model qwen2.5:1.5b --no-chat`.
  3. Run any `Agent.run(...)` (or `examples/sdk/tool_agent.py`).
  4. Result: `ProviderError: PROVIDER_ERROR: The configured model provider
     failed before it could return a decision (InvalidURL: Invalid port:
     ':1]')`. Reproduced identically against the Ollama provider
     (127.0.0.1:11434) and a custom OpenAI-compatible provider
     (127.0.0.1:8080).
- **Root cause (isolated):** `ProviderHTTPClient`
  (`modules/llm/providers/transport/client.py`) builds
  `httpx.Client(follow_redirects=True, trust_env=True)`. With httpx 0.29.0,
  env-proxy parsing of the `NO_PROXY` entry `::1` raises
  `InvalidURL: Invalid port: ':1]'` — plain
  `httpx.Client(trust_env=True).get("http://127.0.0.1:11434/api/version")`
  fails the same way with no OpenMinion code involved, and succeeds the
  moment `NO_PROXY` is sanitised to `localhost,127.0.0.1`.
- **Expected:** loopback provider calls should not be broken by proxy-env
  parsing (loopback is bypassed anyway); failing that, the error should
  name the proxy environment as the cause instead of telling the user to
  "retry or switch models".
- **Impact:** on affected machines the SDK cannot make a single model call
  out of the box — including fully local, no-network providers — and the
  failure looks like a provider outage.
- **Workaround used by ChangeWatch:** sanitise `NO_PROXY`/`no_proxy` to
  `localhost,127.0.0.1` before importing openminion. It now lives in
  `changewatch/__init__.py` so it applies on ANY import of the package:
  it used to live only in the CLI entrypoint, and the live smoke test
  (which imports the pipeline directly) hit F2 on every model call —
  ground, both reviews, and compose all failed with ProviderError in
  under a minute, and the publish delegator raised it out of the run.
  The publish stage now also catches a provider failure in the
  delegator turn and falls through to the next attempt / the
  deterministic fallback instead of crashing a composed run.
  Covered by deterministic tests (tests/test_env.py).
- **Issue:** https://github.com/openminion/openminion/issues/897

## F3 — Default provider `timeout_seconds` is 60, too small for local models

- **Issue:** https://github.com/openminion/openminion/issues/898

- **Observed:** both the `ollama` and `openai` provider entries written by
  `openminion setup` carry `timeout_seconds: 60`. A local 1.5B model on CPU
  generates ~4 tokens/s, so a routine 300-token agent reply needs ~75 s and
  every turn dies against the 60 s provider timeout.
- **Expected:** setup for a local provider (or `doctor`) should warn that
  the default request timeout assumes a hosted provider's latency.
- **Workaround:** raise `timeout_seconds` to 1200 in `agents.json`
  (documented in ChangeWatch's README).
- **Addendum (same build, added as a comment on issue #898):** a third
  layer exists — the brain's plan budget `plan_auto_scale.max_elapsed_ms`
  (default 300_000) stops slow turns with a plain-text
  `Stopped: turn time limit reached (300s/300s)` result and **no
  exception**, so application code sees a "successful" run whose text is
  the stop notice. It is adjustable only via
  `module_configs.brain.plan_auto_scale` in `agents.json` (we set
  3_600_000) or a `brain.yaml`; neither `setup` nor `doctor` mentions it.

## F4 — `setup` for a keyless local endpoint demands a credential env var

- **Issue:** https://github.com/openminion/openminion/issues/899

- **Observed:** `openminion setup --provider custom-openai-compatible
  --base-url http://127.0.0.1:8080/v1 ... --no-chat` fails with
  `Missing credential for Custom OpenAI-compatible endpoint. Export
  OPENAI_COMPATIBLE_API_KEY or confirm local config storage interactively.`
  A llama.cpp server needs no key; in non-interactive mode the only path
  is exporting a dummy key. (The key is correctly NOT stored inline —
  config keeps `api_key_env` — but the non-interactive flow should accept
  an explicit `--no-key`/empty credential for loopback base URLs.)
- **Impact:** friction + a confusing signal that a secret is required for a
  local, unauthenticated endpoint.

## F5 — Cross-process session recall confabulates despite a persisted transcript

- **Repro:** process A: `Agent(session_id="probe-session-persistence")`,
  run "Remember this codename for our project: teal-falcon-42. Reply with
  OK." → replies OK. Process B (new process, same `OPENMINION_HOME`, same
  `session_id`): run "What is the codename for our project?" → answers
  **"Changewatch-minion"** — a value invented from ambient workspace
  context (the working directory name), not the stored fact.
- **Storage evidence (sqlite, `state/openminion.db`):** the session record
  and both turns' messages persisted correctly across the process boundary;
  the fact is present in the transcript. `memory_records` contains **zero**
  rows — nothing was ever promoted into the memory store by either turn.
- **Transcript pollution:** the single inbound "Remember…" message appears
  **5 times** in the session's messages (appended once per internal
  continuation/retry of the turn), while the outbound reply appears once.
- **Expected:** a same-session recall should answer from the persisted
  history ("teal-falcon-42"), and a stored fact should either land in
  `memory_records` or the docs should state plainly that `session_id`
  continuity is transcript-only and recall depends on context assembly.
- **Impact on ChangeWatch:** the design originally relied on session
  recall for its "what changed since last time" feature. After this probe
  it carries the previous run's structured profile explicitly instead
  (see `changewatch/pipeline.py` stage 3) — the session is still used
  within a run, but cross-run memory no longer depends on recall.
- **Issue:** https://github.com/openminion/openminion/issues/896

## F6 — Injected `task_update` schema carries a regex `pattern` that GBNF-converting servers reject: every tool call fails

- **Severity:** total breakage of tool use against llama.cpp-class local
  servers (the documented custom-endpoint route).
- **Issue:** https://github.com/openminion/openminion/issues/900
- **Symptom:** any `Agent` with tools, run against llama.cpp
  (`llama-server --jinja`) via the `custom-openai-compatible` preset,
  fails every decide call:
  `ProviderError: openai request failed with HTTP 400: Failed to parse grammar`.
  Tool-less and structured-output calls succeed.
- **Root cause (bisected against the captured wire request):** the brain
  injects a `task_update` argument into **every** tool's parameter schema
  (`modules/brain/loop/context/task_context.py`). Its nested
  `TaskCondition.key` carries `pattern: "^[\\w.-]+$"`. llama.cpp converts
  tool schemas to a GBNF grammar and its converter cannot translate the
  `\w` class in that pattern.
  - Verbatim captured request → 400.
  - Remove `task_update` → 200. Remove **only** `pattern` (keep `$ref`)
    → 200. Inline the `$defs` but keep `pattern` → 400. Strip
    `maxLength`/`minLength`/`maxItems`/`minimum` but keep `pattern` → 400.
- **Expected:** the injected schema should stay within the JSON-schema
  subset that grammar-converting transports can express (e.g. spell the
  class as `[A-Za-z0-9_.-]`, or keep `pattern` out of the wire schema and
  validate it runtime-side), or the failure should name the offending
  schema instead of a bare "Failed to parse grammar".
- **Impact:** tool use — the SDK's core value — is unavailable on a
  mainstream local-inference server, and the error gives no hint that an
  SDK-injected schema (not the user's tool) is at fault.
- **Workaround used by ChangeWatch:** `scripts/schema_shim.py`, a
  loopback proxy that strips `pattern` keys from tool/response schemas
  in transit (the runtime validates arguments itself; the keyword is a
  model-facing hint) and logs every removal.

## F7 — `forced_tools` can end a turn with 0 tool calls; `tool <name>` direct request also does not execute

- **Issue:** https://github.com/openminion/openminion/issues/909
- **Severity:** tool grounding silently fails on small local models; the
  turn reports success with no tool evidence.
- **Repro 1 (forced_tools):** coordinator Agent, tools
  `[get_change_summary, get_file_diff]`, `forced_tools=
  ["get_change_summary"]`, prompt asking it to call the tool first and
  then summarise a static git-diff range. Result (runs/run1-cli.out):
  `llm_calls: 3, tool_calls: 0`; turn text is a freshness refusal
  ("Missing live-data evidence for a freshness-sensitive answer") — the
  freshness classifier labelled a static diff summary time-sensitive,
  and the runtime refused instead of running the forced tool.
- **Repro 2 (direct form):** same agent, whole user message
  `"tool get_change_summary"`. Result (runs/probe_direct_tool.py):
  `llm_calls: 1` (entry), `tool_calls: 0`; text: "I could not safely
  update the task conditions." Source check confirms the direct form
  reaches the entry call's tool specs
  (`orchestration.py::_explicit_direct_tool_names_from_user_input` +
  `_with_forced_runtime_tool_specs`), but the entry call is still an
  LLM call — the model must choose to emit the tool call, and this
  model answers in prose instead.
- **Expected:** a forced tool should be invoked before any freshness
  obligation can refuse the turn, or the turn should fail loudly; the
  `tool <name>` form should execute without depending on the model.
- **Workaround used by ChangeWatch:** collect the evidence
  deterministically from the same function the tool wraps and inline it
  in the prompt (`changewatch/pipeline.py` stage 1); the coordinator
  narrates from provided facts. Narration is best-effort — a narration
  failure no longer kills a run whose evidence is already in hand.

## F8 — `output_type=` structured output is unreliable on the 1.5B local model; retries can hit the freshness guard

- **Status:** not yet filed as an issue — the failure is model-side
  (wrong-shape JSON / prose refusals), and F7 already covers the
  `forced_tools` + freshness-guard interaction. Revisit if a maintainer
  asks for a structured-output repro.
- **Observed (run 1, runs/run1-fixed-cli.out):** three reviewer attempts
  across two clusters, zero valid `FileClusterReview` objects:
  - docs attempt 1: model returned an internal decide payload
    (`{'purpose': 'decide', ...}` + a valid `tests_missing` field) —
    required fields `cluster`/`summary`/`risk_level` missing.
  - docs attempt 2: freshness refusal in prose ("I couldn't
    provide ... sources and an exact date") — the retry re-sent the
    diff and the classifier refused again.
  - src attempt 1: model returned a runtime-stats dump
    (`{'a2a_calls': 2, 'ticks': ..., 'tool_calls': 160}`).
  - src attempt 2: freshness refusal in prose again.
- **Interpretation:** the 1.5B model cannot reliably produce the
  requested JSON through the SDK's `output_type=` path — it copies
  other JSON-shaped objects from its context (decision scaffolding,
  run stats) or refuses. The `output_type` grammar does not prevent
  wrong-shape objects from reaching validation.
- **Workaround used by ChangeWatch:** `changewatch/structured.py` —
  ask for prose with one literal JSON example, extract the first
  balanced JSON object, validate with Pydantic, retry with a SHORT
  prompt (validation error + example only, so the retry does not
  re-send the diff and re-trigger the freshness guard). The composer
  additionally falls back to a deterministic intro assembled from the
  validated reviews (logged + noted in the report header) so the
  pipeline never dies on the intro. Deterministic tests:
  `tests/test_structured.py` (9 tests).

## F9 — Handoff publish fails stochastically when the model must carry the report text

- **Status:** workaround implemented in ChangeWatch; not yet filed —
  the failure is the 1.5B model failing to emit a handoff, and F7/F8
  already document the model-side weakness. Revisit if a maintainer
  asks for a handoff repro.
- **Observed (run 1b, runs/run1b-retry-cli.out, 35 min, exit 4):** the
  demo gate's deny attempt worked exactly as designed (handoff
  attempted, approval callback denied it, "Confirmation denied. The
  action was not run.", no file written). The approved attempt then
  failed: the delegator replied "I could not safely update the task
  conditions. Please restate the current task and its required
  conditions." — the same confused refusal the `tool <name>` probe
  produced — and never handed off, so no file was written
  (`published: false`). Same prompt shape, different outcome across
  the two attempts: the handoff emission itself is stochastic on this
  model, and it degrades further when the prompt carries a ~2–3 KB
  report payload to copy.
- **Observed again, harder (run 2, runs/run2-cli.out, 47 min, exit 4):**
  the staged-content fix did NOT save the publish. All four attempts
  (1 deny + 3 approved) were refused by the freshness guard before
  any handoff could happen — the delegator answered "I couldn't
  provide a grounded current finance answer because Missing
  live-data evidence for a freshness-sensitive answer" (twice) and
  the same template as a "current news answer" (twice), and
  `forced_tools=["transfer_to_publisher"]` never fired in any of the
  four attempts (0 tool calls — the F7 pattern, now at the publish
  stage). Likely trigger: the delegator shared the pipeline
  `session_id`, whose transcript is full of pricing/money language
  from the report under review, so the guard classified the publish
  turn as a time-sensitive finance question. The composed report
  (sha256 `ed11052c…fa6fa`, delta present, errors []) was lost anyway
  — only its hash survives in the log.
- **Workaround used by ChangeWatch:** the report content is staged
  for the publisher's no-arg `write_report` tool
  (`changewatch/publish.py: stage_report_content`); the delegator
  hands off a one-sentence instruction and never carries the report
  text through model tokens. The permission boundary is unchanged
  (WRITE-scope tool, publisher-only, approval-gated handoff), and the
  pipeline still verifies the written file byte-matches the composed
  report. Approved publish attempts are retried (up to 3) so a flaky
  handoff cannot lose a composed report. Since run 2, two more layers:
  (1) the delegator runs in a fresh session
  (`<session>-publish`) so the pricing transcript cannot trip the
  freshness guard; (2) if every approved attempt still fails, the
  pipeline deterministically writes the already-rendered,
  already-hashed markdown itself
  (`changewatch/publish.py: write_staged_report`, gated by
  `fallback_allowed` — it can only fire after an approved attempt, so
  a deny-only run still writes nothing). The write is byte-identical
  to what the publisher's tool would have written, and the summary
  records `published_via: "handoff" | "deterministic-fallback"`.
- **Update (run 2b, runs/run2b-cli.out):** the fresh session did NOT
  prevent the refusals (deny + 2 approved refused; the 3rd approved
  DID emit the handoff and it was ALLOWED — the first successful
  emission since run 1b — but the publisher's turn then failed after
  ~11 min with "Tool execution failed" and no file written). The
  fallback saved the run again. Tally for the handoff path on this
  model: refusals, echoing the instruction, and now a
  tool-execution failure — the handoff is unreliable end to end, and
  the deterministic fallback is what makes the pipeline deliver.
- **Update (run 2c, runs/run2c-cli.out):** a pipeline bug of OUR own,
  not the SDK's — the publish loop treated any existing file as
  "published". The deny pass found run 2b's report still on disk,
  recorded `published_via: "handoff"`, `published_exact_match:
  false`, and skipped every approved attempt plus the fallback.
  Fixed: the loop now requires the file to byte-match this run's
  markdown (`changewatch/publish.py: file_matches_markdown`); a
  stale file is logged and ignored.

## F10 — The composer confabulates the cross-run delta and echoes the previous run's headline

- **Status:** workaround implemented in ChangeWatch (deterministic
  delta + headline-echo guard); not filed — the failure is the 1.5B
  model writing free text about stored state, and F5 already
  documents the same confabulation mode in session recall.
- **Observed (run 2b, runs/run2b-cli.out):** the composer produced a
  delta of "No changes in the `total` function implementation details
  or public API data formats." — contradicting the report's own
  change set (+7/-2, commit "keep cents in pricing; add pricing
  test") and its tests review ("New test file added"). Its headline
  was the run-1 src review copied word for word ("The code is
  updated to round each line to whole units." — that is v1..v2's
  change, not v2..v3's). The structured reviews in the same report
  were correct; only the two free-text fields failed.
- **Observed again (run 2c, runs/run2c-cli.out):** delta "No new risk
  areas have been identified." — vague, says nothing about the
  change. Score for the model-written delta across three runs: 1
  correct (run 2), 1 wrong, 1 empty of content.
- **Workaround used by ChangeWatch:** the delta is no longer asked
  of the model. `changewatch/report.py: deterministic_delta` derives
  it from the stored previous profile (range, headline, per-cluster
  risk) + the deterministic git facts (commit subjects, files,
  +/− lines) + the current reviews' risk movements: "Since v1..v2:
  keep cents in pricing; add pricing test (1 commit(s), 2 file(s),
  +7/-2). src risk unchanged (low); tests is a new cluster (low);
  docs no longer changed." A headline that repeats the previous
  run's headline or any cluster summary verbatim is replaced with
  the deterministic headline (`headline_is_echo`). Both are covered
  by deterministic tests (tests/test_report.py).
- **Follow-on (run 2d):** profiles are now stored one file per range
  (`runs/profiles/<repo>-<range>.json`) and the previous profile is
  the newest stored profile whose range differs from this run's
  (`select_previous_profile`). Run 2d had read run 2c's v2..v3
  profile as its "previous run" and wrote the delta "Since v2..v3"
  for a v2..v3 report — the delta's substance was right, its frame
  was self-referential. The v1..v2 profile was reconstructed from
  run 1c's run log and stored under the new scheme.

<!-- Further findings are appended as the build proceeds. -->
