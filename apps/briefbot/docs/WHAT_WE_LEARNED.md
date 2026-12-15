# What We Learned — BriefBot

- The SDK's core loop (Agent + tool + typed output + config + sessions)
  works end to end on a fully local, $0 model — but the rough edges in
  [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md) are all things a
  first-time builder will hit, and most of them fail with errors that don't
  point at the real cause (empty channel, bracketed `no_proxy`, model-name
  passthrough, 60 s provider timeout).
- The single most impactful fixes for a small local model are: native tool
  calling, temperature 0, an explicit command-style user message, a
  JSON-only final-output instruction with a skeleton, and generous timeouts
  (turn + provider).
- A deterministic tool (`fetch_page`) plus a typed output is a good shape
  for a small-model agent: the deterministic part can't be misread, and the
  typed output makes a wrong answer visible instead of plausible.
- Actionable product feedback: default `agents.json` scaffolding should
  include `default_channel`; the Ollama provider should strip a leading
  `ollama:` model prefix; httpx proxy-env parsing should tolerate bracketed
  IPv6 `no_proxy` entries; and the default turn/provider timeouts should
  account for local CPU models, or at least warn when they are likely to
  fire.
