# Sample Telegram Morning Report

The 14 Dec 2026 report as posted to [`t.me/cortensor_night_shift`](https://t.me/s/cortensor_night_shift), written by the model (OpenRouter, Gemini 2.5 Flash-Lite), checked number by number against SQLite (`verify_report_grounding`), line-checked (`report_lines_match_metrics`), and approved by the read-only verifier subagent (`verdict: "approved"`, `template_used_because: null`):

```text
Cortensor Night Shift — 2026-12-14
- Chain: 3330366 blocks, 33071 tx today.
- Block time: 4.7s avg.
- Nodes: 19 active / 36 registered.
- Portal: health check ok, 11 sessions; model probe today: 2 of 4 models answered.
- Gas price: 0.29.
- Total addresses: 172.
What changed since yesterday: active nodes unchanged, tx today +5055, blocks +16792.
Incidents: None in the last 24 hours.
```

Every number in the digest matches the stored SQLite metrics and the day's Portal probe. Since 15 Dec 2026 the model may also append an optional one-sentence `Takeaway:` line (comparing today with the 7-day baseline, yesterday, or Portal health), subject to the same grounding scan and verifier audit.

When the model draft fails any check, the deterministic report goes out instead. It has the same layout and is built from the same stored numbers.

*(Historical note: the earlier 4 Dec 2026 sample carried a wrong comparison window — "1 more active node" when both reports showed 19 — and the latest block height on the Chain line. Both defects were fixed and locked with regression tests; see [FIELD-REPORT items 9 and 14](FIELD-REPORT.md#found-in-the-second-days-report-and-logs-4-dec-2026).)*
