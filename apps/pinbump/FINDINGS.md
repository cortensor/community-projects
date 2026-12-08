# Building Blocks Tested

Package: `openminion==0.1.25`, Python 3.12.13, macOS 26 (Apple Silicon).
Live model: OpenRouter `openai/gpt-4.1` (final runs) and `openai/gpt-4.1-mini` (first runs), 2026-12-07/08 UTC; total spend for all live runs about $2.6 . Offline probes use OpenMinion's built-in
`echo` provider so they run without a key: `uv run python probes/probe_offline.py <echo agents.json>`.

## Summary

| Building block | Used for | Result |
| --- | --- | --- |
| `Agent` + `config_path` | analyst, writer | works; one `Agent` reused across 14 entries with a fresh `session_id` per entry |
| `@tool` READ_ONLY / idempotent | `find_usages`, `read_lines` | works well once the model can reach facts only through tools: 2-7 calls per entry, no invented paths |
| `@tool` WRITE_SAFE + `dangerous=True` | `write_pin` | works: the policy paused the dangerous write and called the callback before the tool ran |
| `approval_callback` | human gate on `write_pin` | works: `approved=True` produced exactly one write; file read back as `openminion==0.1.25` |
| `output_type` (Pydantic) | `Verdict`, `Review` | fails in tool-using turns (F10); works in tool-free turns |
| `subagent()` | skeptic reviewer | works: skeptic confirmed or downgraded each "breaking" verdict in its own session |
| sessions (`session_id`) | one per changelog entry | works; session ids are listed in the report run log |
| `forced_tools` | writer must call `write_pin` | not enforced: see F2 |
| `ProviderError` / `TurnTimeoutError` | per-entry error capture | raised errors are clean; runtime fallbacks arrive as text, not errors (F7-F9, #1021) |
| `openminion setup` / `doctor` | project-local config in `./.om` | works; see F4 |

## Findings

## Live run numbers (demo fixture, 14 entries, gpt-4.1)

From `docs/demo-run-report.md` (the recorded demo run): 11 of 14 entries classified
(3 breaking, 2 behavior, 6 none), 3 unclassified, 335 s wall time. 12 attempts out of
the run were replaced by runtime fallbacks before PinBump's retry: 8 x closure judge
unavailable, 3 x task_update rejected, 1 x formatter output not JSON. Every one of
the 3 unclassified entries failed only because of these fallbacks; the analyst's tool
calls in those turns were correct.

With `gpt-4.1-mini` and the first PinBump design (long user turn, `output_type` on the
tool-using agent) 0 of 4 entries were classified in 12 attempts. Each workaround
below moved the number: short user turn + `get_entry` tool (F7), dateless ids (F8),
plain numbers (F9), two-phase typing (F10).

### F1. CHANGELOG headings carry dates, not versions

- **What:** `CHANGELOG.md` sections are titled `## Current package line - 2026-11-21`.
  No heading names the version it shipped in. To answer "what changed between
  0.1.18 and 0.1.25" a tool (or a person) must join PyPI upload dates to the
  heading dates. Same-day releases and late tagging would make that join ambiguous.
- **Impact:** every builder upgrading across eight releases in one month reads
  104 entries with no version anchor.
- **Suggestion:** add the version to each heading (`## 0.1.24 - 2026-11-21`) or
  keep a `releases/<version>.md` index that lists the entry ids it contains.

### F2. `forced_tools` is not enforced and no signal says so

- **Repro:** `probes/probe_offline.py` with the echo provider:
  `Agent(tools=[ping], forced_tools=["ping"]).run("hello")`.
- **Expected:** the run fails, or `result.metadata` reports that the forced
  tool was not called.
- **Actual:** `run_state == "completed"`, `ping` never ran, and no metadata key
  mentions the forced tool. A caller that relies on `forced_tools` for a side
  effect (PinBump's `write_pin`) must read back state itself to notice.
- **Live model:** with `openai/gpt-4.1` the writer called `write_pin` on the first try, so the gap only shows when a model skips the call; PinBump reads the file back either way. Tracked upstream as #724 / #934.

### F3. `"openminion: "` prefix on `result.text`

- **Repro:** same probe; `result.text == 'openminion: hello'`.
- The prefix also ends up in `AgentOutputValidationError.raw_text`, so the raw
  output an application logs is not the model's output. Already tracked upstream
  as openminion/openminion#1022; confirmed on 0.1.25.

### F4. `openminion setup` will not write a config before the key exists

- **Repro:** `env -u GROQ_API_KEY openminion --home-root ./x setup --provider groq --model llama-3.3-70b-versatile --no-chat`
- **Actual:** `Setup failed: Missing credential for Groq. Export GROQ_API_KEY or confirm local config storage interactively.`
- **Why it matters:** the generated config only stores `env:GROQ_API_KEY` as a
  reference, so the key is not needed to write it. Non-interactive setup in CI
  or a project template (write config first, inject secret at run time) is blocked.
- **Suggestion:** with `--no-chat` and without `--check-provider`, write the
  config and print a warning that the credential is not set.

### F5. Missing config raises an internal exception type

- **Repro:** `Agent(config_path="/nonexistent/agents.json").run("x")`
- **Actual:** `openminion.base.config.manager.ConfigManagerError`, which is not
  in `openminion.__all__` and is not a `ProviderError`. Applications that catch
  only the documented public errors crash with a traceback.
- **Suggestion:** export a public configuration error, or raise it from
  `Agent.__init__` with a remediation line (`run openminion setup`).

### F6. `dir(openminion)` hides the lazy public exports

- `openminion.__all__` lists `ProviderError`, `subagent`, `Handoff`, … but
  `"ProviderError" in dir(openminion)` is `False` because the module has no
  `__dir__`. REPL and IDE completion show only `Agent` and `tool`. A two-line
  `__dir__` returning `__all__` fixes it.

### F7. A long, multi-line user turn fails the task-entry quote check on every attempt

- **Where:** `modules/brain/loop/context/task_context.py::updated_task_context`:
  `if not patch.user_quote.strip() or patch.user_quote not in user_input: raise ValueError(...)`.
- **Repro:** PinBump v0.0 sent the changelog entry plus usage sites as the user
  turn (about 1,200 characters, several lines, backticks). With `gpt-4.1-mini`
  the first tool call carried `task_update.user_quote` set to (almost) the whole
  input, the exact-substring check failed, and the turn ended with
  `"I could not safely update the task conditions. Please restate the current task..."`.
  12 of 12 attempts across 4 entries failed this way. Instrumented with
  `probes/probe_task_update.py` (wraps `resolve_entry_task_update` and prints the
  `ValueError` and the patch).
- **Workaround in PinBump:** the user turn is one short line; the entry text and
  usage sites come from a `get_entry` tool. After that change: 0 rejections.
- **Suggestion:** compare after whitespace normalization, or accept a quote that
  is a prefix of the input. Adds data to #719 (same message, different trigger).

### F8. A date in the user turn makes the answer require "exact-date evidence"

- **Repro:** user turn `Classify changelog entry 2026-12-02#16 for this project.`
  (the date is part of an id). The freshness classifier marks the turn
  time-sensitive and the verifier replaces a correct, code-grounded answer with
  `"I couldn't provide a grounded current other answer because Missing exact-date evidence..."`.
- **Workaround:** model-facing ids carry no date. Related to #726 (freshness
  verifier on local, time-independent tasks); this is a concrete trigger for it.

### F9. The closure judge copies an id into `memory_use_refs` and the turn is thrown away (new)

- **Where:** `modules/brain/execution/runtime/closure/evaluator.py::_validate_closure_memory_use_refs`.
- **Repro:** user turn `Classify changelog entry C1 ...`, tools answer correctly,
  judge returns `satisfied=true, next_action="close"` with
  `memory_use_refs=[{"record_id": "C1", ...}]` while `state.decision_memory_refs == []`.
  The validator raises `judge memory use references unavailable memory`, the
  wrapper swallows it, and the caller gets `"[act] closure judgment unavailable"`.
  The exception text is not reachable without a monkeypatch (#1021).
- **Workaround:** plain numbers ("entry number 1") instead of id-like strings.
- **Draft upstream issue:** `docs/UPSTREAM_ISSUE_DRAFT.md`.

### F10. In a tool-using turn the closure judge's prose replaces the model's final text

- **Where:** `modules/brain/loop/adaptive/finalization.py::_finalize_closed_observation`:
  `if closure_final_answer: final_text = closure_final_answer`.
- **Effect:** `Agent(tools=[...], output_type=Model)` cannot work reliably: the
  model's JSON is replaced by the judge's summary sentence, and `Agent.run`
  raises `AgentOutputValidationError`. `probes/probe_task_update.py` shows the
  same agent succeeding without tools and failing with one read-only tool.
- **Workaround:** two phases. The tool-using analyst ends with four labelled
  lines that PinBump parses; a tool-free `output_type` formatter agent is the
  fallback. Related to #720 (judge replaces an output_type answer with a
  truncated copy); this is the tool-turn case where it is replaced with prose.


