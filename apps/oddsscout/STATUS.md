# Status — OddsScout

- **Version:** v0.1.0
- **Status:** active; submitted for Cortensor Hackathon #5
  (DoraHacks BUIDL https://dorahacks.io/build/54280)
- **Verified:** real model path through the SDK (local Ollama
  qwen2.5:1.5b, zero credentials); one-run demo shows extraction,
  odds ranking/filtering, model brief, approval gate and ledger
  dedup; 7 unit tests pass.
- **Known issues:** small local models must not do arithmetic (design
  rule, see README); `NO_PROXY` with bracketed IPv6 entries breaks the
  local provider client — run with `NO_PROXY=localhost,127.0.0.1`.
  Details and reproduction steps in `docs/BUILDING_BLOCKS_TESTED.md`.
- **Roadmap:** hosted-provider presets, scheduled daily scans,
  per-platform contest scrapers feeding the same ranking core.
