# RELEASE — research-brief-agent

All notable changes to this project. Format follows [Keep a Changelog](https://keepachangelog.com/),
versioning follows [Semantic Versioning](https://semver.org/).

---

## [v0.1.1] — 2026-11-29

Documentation and portability pass driven by external code review. No change to the agent's
user-visible behaviour: same CLI, same seven-section demo, same brief format.

### Added
- `STATUS.md` — project status, capability table with evidence, roadmap, known issues
  (required by `cortensor/community-projects`).
- `RELEASE.md` — this changelog.
- `MANIFEST.txt` — `sha256  relative-path` for every delivered file, used to verify the handout.
- `README.md`: new `## 演示视频` section with the unlisted YouTube demo link, plus a `## License`
  section.
- `save_brief`: sections are now checked as **headings** (`^#{1,3}\s*<section>`) instead of plain
  substring matches, and each section must hold at least 10 characters of body text. A document
  that merely mentions the six keywords in one paragraph is now rejected.
- `tests/test_tools.py`: three new cases — keywords crammed into a single line, a heading with an
  empty body, and a check that `BRIEFS_DIR` follows the tool file rather than the process CWD.
  Suite is now 9/9.

### Changed
- `run_visible.py` — rewritten as a portable wrapper at the repository root. Paths are derived from
  `__file__`, CLI arguments are forwarded to `demo.py`, state files and the single-instance lock live
  in the system temp directory, and the topmost-window logic is skipped on non-Windows platforms.
  (The previous version was a local scratch script with a hard-coded absolute path.)
- `tools/save_brief.py`, `tools/fetch_source.py` — the briefs directory, the page cache and the CA
  bundle directory are now derived from the tool file's own location instead of `os.getcwd()`.
  Running `python <project>/agent.py "topic"` from an unrelated directory no longer scatters
  `briefs/` and `.cache/` into that directory.
- `agent.py`, `demo.py` — `session_id` is derived from a `sha256` fingerprint of the topic instead of
  the built-in `hash()`. CPython randomises `PYTHONHASHSEED`, so the old value changed on every
  process start; the same topic now maps to the same session id across runs and machines.
- `tools/http.py` — third-party fetch library loggers are muted to `CRITICAL` and detached via
  `disabled`, and a domain that already failed on the Scrapling channel is routed straight to the
  `curl` fallback for the rest of the process. A dead site costs one attempt instead of one per
  retry, and the run log keeps a single informational line about the channel switch.
- `demo.py` — long model calls print a live elapsed-time ticker, so the terminal is not silent for
  minutes during screen recording.
- `requirements.txt` — pinned to the versions actually exercised here: `openminion==0.1.24`,
  `scrapling==0.5.1`.
- Documentation: run command stated in its real positional form (`python agent.py "topic"`).

### Fixed
- `BUILDING_BLOCKS_TESTED.md` and `demo/demo-script.md`: `stats` figures now match the recorded run
  of 2026-11-28 verbatim (`input_tokens` 81,925, `output_tokens` 3,473, `cache_read_tokens` 32,640,
  `llm_calls` 9, `tool_calls` 6, `tool_errors` 2, `duration_ms` 49,995 ms). A later re-run of the
  same topic produced `tool_calls: 4` and is described as such, not as the recorded run.
- `notes/01-building-blocks-tested.md`: the two remaining stale figures ("6 tool calls, 0 errors",
  "8 calls") now agree with the main document.

---

## [v0.1.0] — 2026-11-28

First working version, built for Cortensor Hackathon #5.

### Added
- `agent.py` — `build_agent()` wiring the OpenMinion `Agent` to two tools, a Bing-backed candidate
  finder with `robots.txt` checks and six query variants, and a strict instruction set (submit task
  conditions first, fetch only the given candidate URLs, stop after 3 successful sources, never
  fabricate when no source succeeds).
- `tools/fetch_source.py` — `@tool` that returns a standard envelope `{ok, verified, content, data}`
  including a structured `retrieved_at`, trims article text to 1600 characters, and caches pages.
- `tools/save_brief.py` — `@tool` that validates the six required sections and writes
  `briefs/<date>-<slug>.md`.
- `tools/http.py` — dual-channel HTTP: browser-fingerprinted fetch first, system `curl` fallback.
- `demo.py` — zero-input, seven-section demo (SDK version, `doctor`, unit tests, live run, full
  brief, same-session follow-up, log evidence), with interpreter self-healing and a guard-retry path.
- `run_visible.py` — visible console window wrapper used for screen recording.
- `tests/test_tools.py` — six unit tests, skipped automatically when the network is unavailable.
- `notes/01-building-blocks-tested.md`, `notes/02-what-we-learned.md`, `demo/demo-script.md`.
- `BUILDING_BLOCKS_TESTED.md`, `WHAT_WE_LEARNED.md` — the two hackathon deliverables.
- MIT `LICENSE`.

### Known limitations at this version
- Per-turn context is capped by the runtime at 100k tokens; the run therefore reads three short
  excerpts rather than full articles.
- The search backend is reachable only from networks where `cn.bing.com` resolves.
- `run_visible.py` hard-codes the local project path (fixed in v0.1.1).

---

[v0.1.1]: #v011--2026-11-29
[v0.1.0]: #v010--2026-11-28
