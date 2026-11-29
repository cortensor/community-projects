# STATUS — research-brief-agent

**Status:** Active · Hackathon submission (Cortensor Hackathon #5, deadline 2026-12-19)
**Version:** v0.1.1 · **Last updated:** 2026-11-29

## What works today

| Capability | State | Evidence |
|---|---|---|
| End-to-end brief generation on a free-text topic | Working | 5 real briefs in `briefs/` (solid-state battery, controlled fusion, graphene, BCI, quantum computing) |
| Real LLM calls through OpenMinion (DeepSeek provider) | Working | `Agent(...).run(...)` with populated `stats` (`llm_calls`, `tool_calls`, `duration_ms`) |
| Two `@tool` tools (`fetch_source`, `save_brief`) | Working | `python -m tests.test_tools` → 9/9 pass |
| Dual fetch channel (Scrapling → system `curl`) | Working | Logged channel switch, no silent failures |
| Multi-turn follow-up in the same session | Working | `thread_id` reuse demonstrated in the demo video; `session_id` is a `sha256` fingerprint of the topic, so it is stable across runs and machines |
| One-command demo with zero input | Working | `python demo.py` → 7 sections, suitable for screen recording |
| Runtime diagnostics | Working | `openminion doctor` → 20 ok / 6 warn / 0 fail |

## Roadmap

- **v0.2** — configurable per-turn token budget (currently the runtime caps a turn at 100k tokens, which limits how many sources one turn can read); retry-aware source ranking so a failed fetch is replaced instead of skipped.
- **v0.3** — pluggable search backends (the current one relies on Bing China, which is not reachable from every network); optional local-model provider for offline runs.
- **v0.4** — brief diffing against the previous edition of the same topic, so recurring runs show what actually changed.

## Known issues

1. **Chinese path breaks TLS.** If the project sits under a path containing non-ASCII characters, `curl` exits with `error 77` (CA bundle unreadable). Workaround already in `tools/fetch_source.py`: the CA bundle is copied to an ASCII path and exported via `CURL_CA_BUNDLE` / `SSL_CERT_FILE`.
2. **Search backend is region-dependent.** `bing_search` targets `cn.bing.com`; from networks where it is unreachable, `find_candidate_sources` returns nothing and the run exits with code 3.
3. **Some sites always time out on the Scrapling channel.** The curl fallback covers them, at the cost of the first 15 s being spent on the failing attempt. Domains proven to fail are remembered for the rest of the process and go straight to curl. The downgrade is irreversible within a process: a single timeout is enough to keep that domain on curl for the whole run, with no retry window.
4. **Article extraction is heuristic.** Title-anchored trimming keeps the first ~1600 characters; pages whose `<article>`/`<main>` markers are missing may still carry navigation noise.
5. **Per-turn context budget.** With 1600 chars per source and 3 sources per run, the run stays well inside the runtime's 100k-token turn budget. Raising either number can trip the budget guard.
6. **`demo.py` needs a working `DEEPSEEK_API_KEY`.** Without it the script exits at section 4 with a clear message rather than fabricating output.
7. **Page cache has no TTL.** A cached page is reused regardless of age, and the returned text is annotated with its original fetch time. For a topic where freshness matters, an old copy could be read as current; a 24 h expiry is the obvious next step.

## Maintainer

`@acevavu191-afk`
