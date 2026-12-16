# Building Blocks Tested

Environment: Linux, Python 3.12.3, `openminion==0.1.27` installed from PyPI
into a fresh venv. Demo provider: Groq free tier, model
`openai/gpt-oss-20b`. Portal / Gemma4: not tested (no access, optional).

| Building block | How we used it | Result |
| --- | --- | --- |
| Agent execution | `Agent(...)` context manager + `agent.run(prompt, timeout_seconds=240)` | Worked; runtime/tools cleaned up on exit |
| Models / providers | `openminion setup --no-chat --provider groq --model ...`, `setup --list-providers`, `doctor --check-turn` | Worked; see retired-model finding below |
| Tools | `@tool(min_scope="READ_ONLY", idempotent=True)` on `score_issue`, `find_similar`; `forced_tools=[...]` | Model called tools; missing-info list in its reply matched tool output |
| Permissions | Fail-closed `approval_callback` (returns False; read-only agent) | No approval was requested for read-only tools, as expected |
| Sessions | Explicit `session_id`, second turn with `--followup`, fresh IDs per demo run | Session/run IDs returned on result; continuity turn supported |
| Typed output | Pydantic `output_type=TriageVerdict`, read `result.output` | First real run returned prose, not JSON - `AgentOutputValidationError` preserved raw text; app now retries once in-session (see below) |
| Diagnostics | `openminion doctor --check-turn`, `ProviderError.code/message`, result `run_id/run_state` | Doctor security checks passed (1 warn: untrusted-content boundary); provider errors typed with request ID |
| Echo provider | `config init --provider echo`, `openminion run "hello"` | Wiring check passed; explicitly NOT a model-backed run |
| Memory / skills / delegation | Not used | Out of scope for this workflow; not claimed |

## What broke / rough edges (real, reproduced)

1. **Retired recommended model.** Setup lists `llama-3.3-70b-versatile` as
   Groq's recommended model; a real run failed:
   `provider failed: PROVIDER_ERROR: ... groq request failed with HTTP 404:
   The model 'llama-3.3-70b-versatile' does not exist or you do not have
   access to it. Provider request ID: req_01m9xs2bwded3b823b7hzyvj28`.
   `llama-3.1-8b-instant` failed the same way. Switching to
   `openai/gpt-oss-20b` worked. The typed error made this diagnosable.
2. **Caller timeout too tight.** With `timeout_seconds=120` a forced-two-tool
   turn on a reasoning model hit `TurnTimeoutError` ("Turn execution timed
   out after 120.00 seconds"). 240s completed. Cold start + model latency
   needs documenting for demo builders.
3. **Typed output vs prose.** First completed model run (2m50s wall) ignored
   the JSON schema and returned a friendly prose reply - content was correct
   (it asked for exactly the missing repro items the tool computed), format
   was not. `AgentOutputValidationError.raw_text` preserved it. TriageDesk
   now does one bounded in-session retry asking for JSON only.
4. **Retry turn lost the issue / empty verdict.** One retry returned
   schema-valid JSON with empty `issue_type`/`severity` and
   `missing_info: ["title", "body"]` - the follow-up turn behaved as if it
   had never seen the issue, despite the same `session_id`. Another turn
   ended with `[act] closure judgment unavailable; turn marked unverified
   and stopped.` TriageDesk now restates the full issue on every retry and
   rejects semantically empty verdicts. Session continuity with small
   models needs a documented contract: what exactly is guaranteed to carry
   over between turns?
5. **Free-tier rate limit is a typed error too.** Repeated runs hit Groq TPM
   limits; surfaced cleanly as `ProviderError` code `RATE_LIMITED` with
   request ID. Good, but the runtime's large per-turn context burns free
   quota fast - a token-usage line in `AgentRunResult.stats` documentation
   would help builders budget.
6. **Setup flag surprise.** `openminion setup --json` without
   `--list-providers` fails with "Setup failed: --json requires
   --list-providers." Minor; a machine-readable setup result would help
   automation.

## Evidence

- Offline tool tests: `python tests/test_tools.py` -> `3/3 tool tests passed`
- Echo wiring run: `openminion: hello echo`
- Real model runs: see README/demo video; raw run logs kept with the
  submission materials (provider, model, session/run IDs stated).
