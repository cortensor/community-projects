# Project Status: Release Brief Agent

**Maintainer:** @Hasanbae0807
**Current Version:** v0.2.0
**Status:** Active (Cortensor Hackathon #5 entry)

## Current state

- Works against `openminion==0.1.25` on Python 3.12.
- One `READ_ONLY` idempotent tool (`summarize_commits_tool`) forced before the
  model answers; deterministic parse/group/count in pure Python, unit-tested 5/5.
- Real model-backed run recorded 2026-12-12: exit 0, output in
  `examples/brief-v0.2.0.md`, shown in the demo video.
- Security audit 2026-12-12: 0 Critical/High/Medium; fixes applied (unique
  session id per run, untrusted-commit delimiters, model-output escaping,
  input size cap). See `SECURITY-AUDIT-2026-12-12.md`.

## Not done

- A post-fix model re-run was attempted 2026-12-14 but the configured
  provider API key was no longer present in the session, so it exited with a
  provider error before any model call. The deterministic test suite was
  re-run the same day: 5/5 OK. The recorded 2026-12-12 run remains the
  model-backed evidence.
- It reads commit subjects only, not diffs.

## Known issues

- The narrative step needs a real, tool-capable provider configured via
  `openminion setup --no-chat`; the echo provider is wiring-only.
