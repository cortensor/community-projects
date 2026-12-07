# Building Blocks Tested

Package: `openminion==0.1.25`, Python 3.12.13, macOS 26 (Apple Silicon).
Live model: <!-- LIVE_MODEL --> . Offline probes use OpenMinion's built-in
`echo` provider so they run without a key: `uv run python probes/probe_offline.py <echo agents.json>`.

## Summary

| Building block | Used for | Result |
| --- | --- | --- |
| `Agent` + `config_path` | analyst, writer | <!-- LIVE_AGENT --> |
| `@tool` READ_ONLY / idempotent | `find_usages`, `read_lines` | <!-- LIVE_TOOLS --> |
| `@tool` WRITE_SAFE + `dangerous=True` | `write_pin` | <!-- LIVE_WRITE --> |
| `approval_callback` | human gate on `write_pin` | <!-- LIVE_APPROVAL --> |
| `output_type` (Pydantic) | `Verdict`, `Review` | <!-- LIVE_OUTPUT --> |
| `subagent()` | skeptic reviewer | <!-- LIVE_SUBAGENT --> |
| sessions (`session_id`) | one per changelog entry | <!-- LIVE_SESSIONS --> |
| `forced_tools` | writer must call `write_pin` | not enforced: see F2 |
| `ProviderError` / `TurnTimeoutError` | per-entry error capture | <!-- LIVE_ERRORS --> |
| `openminion setup` / `doctor` | project-local config in `./.om` | works; see F4 |

## Findings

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
- **Live model:** <!-- LIVE_F2 -->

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

<!-- LIVE_FINDINGS -->
