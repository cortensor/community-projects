# What we learned

Tallyman is an unattended, tool-heavy SDK application: one agent turn reads source, writes a script, runs it in
two sandboxes, fixes it and submits it. That shape found the places where OpenMinion 0.1.26 still assumes an
interactive operator. Everything here was hit while building, and each item has a reproduction or a recorded
run. Items already tracked upstream are cited, not re-reported. Three are new; each has a reproduction under `repro/` that needs no model.

## 1. Budget stops look like successful answers

**What happened.** The first authoring turn made 13 tool calls and 17 model calls, then stopped. `result.text`
was *"answer-only budget finalization did not produce final text, so preserved tool evidence is returned"*, yet
`run_state` was `"completed"`, `tool_loop_termination_reason` was `"model_final"` and `finish_reason` `"stop"`.
The turn had used 97,986 input tokens against the hard default `max_total_llm_tokens=100_000`
(`modules/brain/config.py:_default_budgets`).

With that lifted, the next stop was the adaptive iteration soft cap: in the default `interactive` mode the turn
ends with `budget.exhausted reason=awaiting_user_extension_approval` and waits for a human "yes", again reported
as `completed`.

**Why it matters.** Each model call carries 6–8k tokens of runtime context, so the 100k cap is roughly 13 calls.
An SDK caller cannot tell a budget stop from an answer without parsing prose.

**What we did.** `OPENMINION_BRAIN_MAX_TOTAL_LLM_TOKENS` / `OPENMINION_BRAIN_MAX_ELAPSED_MS` (documented only in
`docs/long-horizon-project-worker.md`) and `brain.adaptive_budget.mode = "autonomous"` with bounded extensions
(present only in the `BrainConfig` schema). `src/tallyman/config.py` writes both.

**Suggestions.** Return a distinct `run_state` (or `TurnError`) for budget stops, like the time-budget case in
#770; add `adaptive_budget` and the token override to `docs/turn-budgets.md`; let `Agent(...)` or the profile set
the token budget instead of a process-wide environment variable.

## 2. Approving a POWER_USER tool does nothing — reported as #1225

An SDK `@tool(min_scope="POWER_USER")` triggers the confirmation path; the `approval_callback` returns `True`;
the policy then denies the call with `missing_tool_scope`, because an `Agent` session's actor scopes do not
include `POWER_USER`. The tool never runs and the run reports `completed`; the model retries and the turn ends
with "repeated identical tool calls detected". Our probe runner executes code, so POWER_USER was the honest
declaration; we had to declare it `WRITE_SAFE` + non-idempotent to make it runnable at all.
Reproduction (no model): [`repro/power_user_scope.py`](repro/power_user_scope.py).

## 3. `setup` pins an absolute session database path — reported as #1226

`openminion config init` / `setup` write `storage.path` as an absolute path under the current data root, and
`OPENMINION_DATA_ROOT` does not override it. Tallyman runs each sweep slot with its own data root; copying the
generated config made every slot write to the first root's database, and two slots working on the same session
id blocked each other with `RuntimeSessionTurnBusyError`. A clean reproduction with the `echo` provider writes
38 session rows into root A while root B gets no database ([`repro/storage_path_absolute.py`](repro/storage_path_absolute.py)). Our workaround is `config.retarget()`.

## 4. No stdio MCP server works on Windows — reported as #1224, fix prepared

Tallyman serves its verdicts over MCP. `openminion mcp test tallyman` failed on Windows with
`OSError: [WinError 10038] An operation was attempted on something that is not a socket`. The stdio transport
registers the server's stdout pipe with `selectors.DefaultSelector()` and calls `select()`
(`tools/mcp/transport.py`, `_fill_read_buffer`); on Windows `select()` accepts sockets only, so the first read of
**any** stdio MCP server fails. A 15-line server reproduces it ([`repro/mcp_stdio_windows.py`](repro/mcp_stdio_windows.py)),
and the same script passes on Linux. The fix keeps the selector on POSIX and, on Windows, moves stdout chunks onto a
queue from a daemon thread — the pattern the transport already uses for stderr — with unchanged timeout and error
types; three regression tests exercise that path on any OS. The MCP integration itself is shown working on Linux in
[`docs/mcp-demo.md`](docs/mcp-demo.md): an OpenMinion agent made 15 calls to Tallyman's tools and answered which
fixes are proven.

Two related notes: MCP tools without `readOnlyHint` are treated as unknown-reversibility writes and stop the turn
for a confirmation (reasonable; Tallyman now declares its tools read-only), and a denied confirmation ends the
whole turn ("Confirmation denied. The action was not run.") rather than returning a tool error the model could
react to. An application that wants to refuse one call — Tallyman's per-issue trial budget, for example — has to
refuse inside the tool, not through the approval path. We learned that by losing a batch of attempts to it.

## 5. Follow-up turns and small models

- A second message in the same session must carry a valid task-context amendment. With three of six models we
  tried, the runtime answered the follow-up with the canned *"I could not safely update the task conditions.
  Please restate the current task"* (tracked as #719, #870, #895). We stopped sending follow-ups: each attempt is
  one long turn in a fresh session, and the previous attempt's trial table is handed over in the new message.
- `Agent(instructions=...)` longer than about 860 characters is cut silently (#811). Our first instructions were
  about 4,000 characters and the agent never reached the procedure. The identity is now 409 characters and the
  procedure travels in the turn message, which stays under the 12,000-character limit (#804).
- Models differ more in protocol discipline than in coding: `qwen3-coder` read source 20+ times without writing a
  probe, `kimi-k2-6` got the canned reply on turn one, `minimax-m3-1-flash` (the preset the maintainers list)
  followed the procedure. A code-enforced read budget (seven reads before the first trial run) fixed
  over-reading for every model.

## 6. Smaller observations

- `AgentRunResult.text` starts with `"openminion: "` (tracked as #1022, #567), and `metadata["model"]` reports
  `brain-orchestrator` instead of the model that answered, so the result alone cannot say which model ran.
- A trivial one-word turn costs 2–4 model calls (entry, two freshness classifications, reflect; tracked in #777).
  `brain.auto_fact_extraction.enabled=false` removes one call per turn for applications that keep their own
  records.
- Cold start on a fresh environment: `import openminion` + first `Agent` took 74 s before bytecode compilation;
  `openminion setup` took 32–45 s. Tallyman provisions wheels with `--compile-bytecode` and writes configs from a
  per-release template instead of running `setup` in every probe.
- The provider request timeout defaults to 60 s. Writing a whole probe is one long completion, and it was cut off
  ("openai request timed out: The read operation timed out"), which cost an attempt (same class as #898 for
  local models). Tallyman sets 300 s.
- In 0.1.26 `openminion.tools` exposes no plugin authoring API (it is marked unreleased in
  `API_COMPATIBILITY.md`), so a scheduled daemon turn cannot call application tools. Tallyman's release watch is an
  application loop.
- `openminion skill test` reports `recipe_step_count: 0` for the bundled `examples/skills/hello`, whose recipe is a
  numbered list as the docs describe.
- Once, a resumed-session turn hung for more than 25 minutes inside a provider call with an established IPv6 TLS
  connection, and `timeout_seconds=900` did not fire. A local endpoint that never answers does raise
  `TurnTimeoutError` after the deadline, so we could not reproduce it and did not report it; the sweep runs each
  issue in a watched subprocess instead.

## 7. What 68 agent-written probes taught us

- **Every automated rejection in the first pass was the probe's mistake.** Ten issues came back `REJECTED`; each
  was reviewed by hand and none held. The causes repeat: the probe tested the issue *title* while the delivered fix
  (and the maintainer's acceptance note) covered something narrower; it invented a contract ("unrelated prefix
  files" spelled `<digest>.ext`, while the fix's own test uses `<digest>backup`); or its harness failed the same way
  on both releases. Two verdict rules came out of that (an identical crash before and after the fix, or a missing file
  in the probe's own sandbox, is not evidence against the fix), and the review step became part of the product:
  nothing `REJECTED` is reported upstream without `tallyman review`.
- **The fix's own tests are the best specification.** Giving the agent the merged pull requests' diff, test files
  first, turned two false rejections into acceptances on the second pass and raised the accepted count from 23 to
  28 (a stricter rule later took three of those back; see section 9). It also made each turn slower: longer context, more tool calls, and more attempts hit the 900 s turn deadline.
- **A probe that cannot see the bug is the common failure, not a wrong verdict.** Nineteen issues ended `VACUOUS`
  in the 0.1.26 sweep:
  the probe passes on both releases. The negative control is what stops those from being reported as proof.
- **Suggestion for the tracker:** the acceptance notes are already precise. A short machine-readable block in the
  note (the entry point to exercise, the input, the expected observable before and after) would let any agent
  verify a release without re-deriving the contract from prose.

## 8. What the release backlog says about the product

The awaiting-release queue is the strongest signal we found. Fixes reach PyPI every few days, and the
maintainer's published-package acceptance is careful work — wheel hash, interpreter, import path, every installed
file. That care is what makes the queue grow. The acceptance notes are precise enough that a model can turn them
into probes, and the negative control catches probes that test nothing. We think this step belongs in the
release pipeline: run the stored probes of every `awaiting-release` issue against each new wheel.

## 9. The next release, checked the next day (0.1.27)

OpenMinion 0.1.27 came out on December 15, the day the first sweep finished. It contained all eight fixes that had
been `NOT_SHIPPED`, so on December 16 Tallyman ran on it: those eight issues, and every accepted probe again on the
new wheel. No model call was needed for any of it, and three things came out of it.

- **A check that names the release proves nothing.** Re-running the accepted probes on 0.1.27 flagged nine
  "regressions"; eight were checks such as "the installed release is 0.1.24" or "store.py has digest 0214…", which
  stop passing on any later release by construction. The same pattern sat behind three acceptances (#779, #915,
  #1051): the only check that told the two releases apart reported which version was installed. The rule now: when a
  check's observations on two releases differ only by the version string or a file digest, it identifies the release
  and does not count as evidence, for a verdict or for a regression. The three are `VACUOUS` now, and the accepted
  count is 25. A probe author (model or person) reaches for those checks because the acceptance notes ask to
  "identify the release"; that item is bookkeeping, not a test of the defect.
- **Some fixes never reach the wheel.** Six of the eight newly shipped fixes change only `docs/`, `CONTRIBUTING.md`,
  `examples/` or `tests/`, and #1133 changes only the getting-started guide; none of those files is in the wheel, so
  a wheel probe can only fail to see them. #1133's probe came back `REJECTED`; the review found the text at tag
  v0.1.27 (`docs/getting-started.md`, lines 315–321) and not at v0.1.26. Tallyman now reads the fix's file list
  first and reports such issues as `NOT_VERIFIABLE_HERE` with the files, before any model call. Across the whole
  backlog, 12 of the 68 fixes touch no file that ships in the wheel. For those, the published artifact to check is
  the tagged source or the docs site; the acceptance notes could say which one.
- **One check is timing-dependent.** #941's c12 (a resumed turn's model request still contains an earlier turn's
  text) failed on 0.1.27 in three runs made while other probes were running, then passed five times; on 0.1.26 it
  passed 7 of 7. What reaches the request depends on what the session's compacted memory context keeps within its
  budget. The resume behaviour itself (which thread a resumed turn joins) passed every time. Recorded in
  `results/941/regress-0.1.27-review.json`, not reported as a regression.
