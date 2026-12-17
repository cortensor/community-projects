# Release Notes — Night Shift

## After v0.1.0 (to 2026-12-17)

- **`/ask`** in Telegram and `night-shift ask` on the command line: the agent picks the stored records that answer a question and the reply is those records, so no number of its own reaches the chat.
- **Bot commands** are read every 10 seconds between collections instead of once per 15-minute round, over one connection kept open.
- **Incident review from the command line**: `night-shift incidents`, `approve`, `reject`.
- **Storage**: raw payloads older than 7 days are cleared; every metric row stays.
- **Reports**: a verifier reply without a verdict is audited once more, and optional lines beyond two are dropped.

## v0.1.0 (2026-12-10)

- **Collectors**: explorer stats and blocks, dashboard node counts, stats and versions, and Portal health into SQLite every 15 minutes, with one retry on a transient network error.
- **Grounded report**: an OpenMinion Agent drafts the morning report from stored numbers only; a deterministic check (`grounding.py`) and a verifier subagent with one read-only tool audit it. If the draft fails, the plain report built from the same numbers goes out and the reason is recorded.
- **Incidents behind an approval gate**: anomaly triggers hand off to an `investigator`; publishing goes through a `@tool(dangerous=True)` approval with a time limit.
- **Node operators**: Telegram `/watch`, `/unwatch` and `/status`, with alerts for stale heartbeats, outdated versions and low commits.
- **Unattended operation**: supervisor loop with resume after restart, daily log rotation, disk cap, outage backoff, hourly public status page, `night-shift replay`.
- **Portal measured daily**: probe of the four Portal models and a side-by-side run of the report prompt, logged with latency and grounding.
- **Upstream**: openminion#968 fixed by PR #983 (released in openminion 0.1.26); openminion#969 fix PR #982 in review.
