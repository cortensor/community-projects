# Sample Telegram Morning Report

The 4 Dec 2026 report as posted to [`t.me/cortensor_night_shift`](https://t.me/s/cortensor_night_shift), written by the model (OpenRouter, Gemini 2.5 Flash-Lite), checked number by number against SQLite and approved by the verifier subagent:

```text
Cortensor Night Shift — 2026-12-04
- Chain: 3150413 blocks, 36996 tx today.
- Block time: 5s avg.
- Nodes: 19 active / 36 registered.
- Portal: ok, 11 sessions.
What changed since yesterday: Network has 1 more active node and 384 fewer transactions.
Incidents: None in the last 24 hours.
```

The "1 more active node" line was wrong: both reports showed 19. The comparison used the last reading before midnight instead of the previous report's reading; the fix and the recomputed line (`active nodes 0, tx today -384`) are in [FIELD-REPORT item 9](FIELD-REPORT.md#found-in-the-second-days-report-and-logs-4-dec-2026). The grounding check passed because 1 and 384 were real deltas of stored readings, just from the wrong window, which is why the window itself now has tests.

When the model draft fails a check, the deterministic report goes out instead. It has the same layout and is built from the same stored numbers.
