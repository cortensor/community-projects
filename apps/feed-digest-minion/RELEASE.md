# Release notes

## v0.1.0 — 2026-12-05

First release, built for Cortensor Hackathon #5.

- RSS/Atom fetching and parsing with the Python standard library only
  (RSS 2.0 + Atom), with per-feed error isolation.
- Seen-GUID state store (JSON, atomic save); items are marked seen only
  after a digest file was actually saved.
- OpenMinion agent workflow: `list_items` / `get_item` as read-only tools,
  `save_digest` as an approval-gated write tool; interactive,
  `--auto-approve yes` and `--auto-approve no` operator modes.
- Same-session continuation turns when a turn ends without saving (small
  models narrate plans instead of calling the final tool), plus a
  same-session follow-up question after a successful save.
- Operator options: `--max-items` per run (default 12), `--session`
  override, `--timeout` per turn.
- Workaround for bracketed-IPv6 `NO_PROXY` entries breaking local provider
  URLs (the app sanitises its own environment and says so).
- 7 offline unit tests for the parser and the state store.
