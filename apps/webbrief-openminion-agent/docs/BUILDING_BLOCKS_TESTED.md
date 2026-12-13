# Building Blocks Tested — WebBrief

WebBrief was built on OpenMinion 0.1.25 (Python 3.12) and exercised
three building blocks in one repeatable, model-backed workflow:
fetch a page, compute text statistics, save a markdown brief, and
report the exact tool outputs back.

## Tool use

- Three typed local tools chained in a single turn: `fetch_page`
  and `word_stats` (read-only), `save_brief` (local write).
- What worked: the model called the tools in order, passed the
  fetched text into `word_stats`, and quoted the returned WORDS,
  TOP_KEYWORDS, and file path verbatim in its final reply
  (proof run 6 Dec 2026, session `cortensor-webbrief-3`, exit 0,
  about 89 seconds; WORDS 293, top keywords cortensor 8, agent 5,
  openminion 5).
- Rough edge: with the default 90-second turn timeout, a three-tool
  workflow on a free-tier model timed out on the final completion
  even though all three tools had already executed. Raising
  `timeout_seconds` to 600 per run fixed it. A per-tool or
  progress-aware timeout would be easier to reason about than one
  wall-clock budget for the whole turn.

## Permissions / action policy

- Read-only tools are declared `@tool(min_scope="READ_ONLY",
  idempotent=True)`. The agent config (`.openminion/agents.json`)
  sets `action_policy` mode `auto`,
  `allow_read_only_without_prompt: true`, and exact-tool `auto`
  rules for the three tools. Everything else still falls back to
  the default `require_confirm`.
- What worked: once configured, all three decisions were logged as
  `allow` with reason `CONFIG_RULE_AUTO` in the local policy
  database, with zero pending confirmations. The audit trail of
  decisions is genuinely useful evidence that the agent did what
  the demo claims.
- Rough edge: before that configuration existed, local tools hit
  an interactive confirmation gate ("Policy confirmation
  required... allow_once / allow_session / deny") and the turn
  ended with no tool executed at all. For a headless or scripted
  run there was no obvious non-interactive path in the error
  itself; we found the config route by reading the SDK surface.
  A clearer error pointing at `action_policy` would save every
  new builder the same detour.

## Sessions

- Each run executes in a named session, and policy decisions are
  recorded per session in the local policy database.
- What worked: naming the proof session made it trivial to pull
  exactly its three allow decisions afterwards and verify zero
  pending confirmations.
- Not tested: memory, skills, tasks, delegation, and diagnostics
  beyond the policy log. WebBrief deliberately stays a small,
  single-workflow agent.

## Environment finding (httpx proxy parsing)

- In an environment where `NO_PROXY`/`no_proxy` contains bracketed
  IPv6 entries (for example `[::1]`), httpx crashes before any
  network call with `InvalidURL: Invalid port: ':1]'` while
  matching proxy patterns. Overriding only the uppercase variable
  is not enough, because httpx reads the lowercase one first.
  `run.sh` sets both to `localhost,127.0.0.1`, which fixes it.
  Steps to reproduce: export `no_proxy='[::1],localhost'`, then
  run any OpenMinion turn that makes an HTTP request. Expected:
  the request proceeds or fails on the network. Actual: an
  `InvalidURL` crash during proxy matching.
