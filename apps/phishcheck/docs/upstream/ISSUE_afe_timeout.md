> **Not filed:** this bug was already reported upstream as [#1293](https://github.com/openminion/openminion/issues/1293) (draft fix [#1296](https://github.com/openminion/openminion/pull/1296)). This draft is kept as independent evidence; the repro and patch here can be offered as a comment on #1293.

# GitHub issue: paste into https://github.com/OpenMinion/openminion/issues/new

**Title:** `brain.auto_fact_extraction.timeout_seconds` never reaches the request: `structured_timeout_seconds` is dropped by the phase-hint filter

---

### Summary

`brain.auto_fact_extraction.timeout_seconds` (default `20`, documented in `docs/turn-budgets.md` as the "transport read timeout for the call") is never applied. Auto fact extraction passes it to its `reflect` LLM call as the hint `structured_timeout_seconds`, and `adapters/llm/request.py::_request_metadata` would turn that into the request's `timeout_seconds` metadata. But `_is_phase_hint_allowed()` in `modules/brain/runtime/context.py` allows the key for no purpose, so it's removed before the request is built. Every turn logs this:

```
context.phase_hints.filtered  {"purpose": "reflect", "dropped_keys": ["afe_user_message", "structured_timeout_seconds"]}
```

### Environment

- openminion 0.1.27 (PyPI), also checked against `main` at `77f0754b`
- Python 3.14.7 on Windows 11 (real runs) and Python 3.13 on Linux (repro)
- Seen with Gemini `gemini-3.6-flash` and Groq `openai/gpt-oss-120b`; the repro below uses the `echo` provider and needs no key

### Reproduce (no API key)

```bash
mkdir afe-repro && cd afe-repro
python -m venv .venv && . .venv/bin/activate && pip install openminion==0.1.27
export OPENMINION_HOME="$PWD" OPENMINION_DATA_ROOT="$PWD/.openminion"
openminion config init --provider echo
python repro_afe_timeout.py
```

`repro_afe_timeout.py` wraps `_request_metadata` to record the `timeout_seconds` each request gets, runs one `Agent.run()`, and prints the reflect-purpose filter event from telemetry. ([Script](https://github.com/theguynextd0r/phishcheck/blob/main/docs/upstream/repro_afe_timeout.py))

**Actual:**
```
phase_hints.filtered (reflect) dropped: ['afe_user_message', 'structured_timeout_seconds']
request metadata timeout_seconds by purpose: [('reflect', None), ('freshness_classify', None), ('freshness_classify', None)]
```

**Expected:** the `reflect` request carries `timeout_seconds: 20` (or the configured value).

### Real-world impact

On a real Gemini run, the extraction call started at 0.8 s and completed at 49.7 s (`llm.call.completed purpose: reflect`). That's a 49 s call against a configured 20 s timeout, on every turn, before the agent's own work begins. With a 240 s turn budget, this plus two other calls used 139 s before the first tool ran.

### Cause

- `modules/brain/execution/runtime/memory/afe.py::_afe_hints` sets `"structured_timeout_seconds": extraction_timeout_seconds`.
- `modules/brain/adapters/llm/request.py::_request_metadata` reads `hints.get("structured_timeout_seconds")`.
- `modules/brain/runtime/context.py::_is_phase_hint_allowed` doesn't allow `structured_timeout_seconds` in `_COMMON_HINT_KEYS` or in any `_PHASE_HINT_KEYS[purpose]` set, so the build-context step deletes it and logs `context.phase_hints.filtered`.

### Proposed fix

Add `structured_timeout_seconds` to `_COMMON_HINT_KEYS`. It's a transport hint, not phase content, and AFE is its only producer, so allowing it everywhere changes nothing else. Regression test: `tests/brain/test_structured_timeout_hint.py`. Without the fix 6 of 7 cases fail; with it 7 of 7 pass. I'm happy to open the PR against `dev`.

(`afe_user_message` is also dropped, but nothing reads it after filtering, so I left it alone.)

---
Found while building PhishCheck for Cortensor Hackathon #5. Full run logs and telemetry timeline: https://github.com/theguynextd0r/phishcheck/blob/main/docs/FINDINGS_LOG.md (R1).
