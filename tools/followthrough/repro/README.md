# Reproductions

Each folder holds one OpenMinion finding from building Follow-Through: steps, expected and actual
behaviour, a script that shows it, and why the script is safe to run. All scripts:

- run on the pinned version (`openminion==0.1.27`) from the repository root with `uv run python repro/<folder>/repro.py`;
- need no model key and no GitHub token, and reach nothing but `127.0.0.1` (a local stand-in for the
  Messages API in `fake_messages.py`, a local OpenAI-compatible endpoint inside the script, or the key-free
  `echo` provider);
- work in a temporary OpenMinion home that is deleted on exit, and start no process that outlives them;
- exit 0 while the finding is still there, 1 once it is fixed upstream, 2 when the control case fails.

| Folder | Finding | Upstream |
|---|---|---|
| [`tool-datetime-argument`](tool-datetime-argument/README.md) | a `@tool` parameter typed `datetime` ends the turn with `RUNTIME_ERROR`; the handler never runs | [#1220](https://github.com/openminion/openminion/issues/1220), open; fix proposed in [#1231](https://github.com/openminion/openminion/pull/1231) |
| [`shared-runtime-turns-run-one-at-a-time`](shared-runtime-turns-run-one-at-a-time/README.md) | agents with decorated tools on one `APIRuntime` run their turns one at a time | [#1222](https://github.com/openminion/openminion/issues/1222), open (related: #371, closed) |
| [`cron-run-ok-without-daemon`](cron-run-ok-without-daemon/README.md) | `cron run` reports ok and `queued` without a daemon; the run never starts | [#1221](https://github.com/openminion/openminion/issues/1221), open; fix proposed in [#1232](https://github.com/openminion/openminion/pull/1232) |
| [`concurrent-first-turns-race-on-migrations`](concurrent-first-turns-race-on-migrations/README.md) | concurrent first turns, or runtimes built at once on one new SQLite file, fail on schema migrations | [#1223](https://github.com/openminion/openminion/issues/1223), open; fix proposed in [#1271](https://github.com/openminion/openminion/pull/1271) |
| [`fact-extraction-timeout-dropped`](fact-extraction-timeout-dropped/README.md) | `brain.auto_fact_extraction.timeout_seconds` never reaches the extraction request, so a slow provider holds every turn's first request (seen on the Cortensor Portal) | [#1293](https://github.com/openminion/openminion/issues/1293), open (related: [#634](https://github.com/openminion/openminion/issues/634), filed by another reporter, a different layer); fix proposed in [#1296](https://github.com/openminion/openminion/pull/1296), draft |

Measured results are in `docs/TEST-RESULTS.md` (OpenMinion findings).
