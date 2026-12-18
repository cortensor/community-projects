# Status

v0.1.0, working, still in development.

Done:
- gateway with repairs, retries, ledger and traces;
- `raw`/`andal` A/B bench and report;
- trust gate with hash-chained receipts;
- doctor;
- lint (7 rules, each tied to an upstream issue);
- 54 offline tests;
- pilot evidence on gpt-oss-20b (OpenRouter);
- Cortensor Portal evidence: calls delivered as HTTP 200 went from 25% (raw) to 81% (andal).

Next:
- Claude Haiku 5.5 control arm: code and tests done, not yet run live;
- Portal `oss-20b` run with a 3600 s turn timeout (in progress), then `gemma4` and `qwen`;
- re-run the pilot after the `task_update` and schema repairs;
- upstream issue for the late `min_scope` crash.
