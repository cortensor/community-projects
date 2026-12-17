# lexwatch release history

## `v0.1.0` (2026-12-17), OpenMinion `0.1.27`

- First release for Cortensor Hackathon #5.
- Deterministic citation checker: citation parser for Brazilian legal references, planalto page parser that drops struck-out wording, charset sniffing for windows-1252 pages.
- OpenMinion agent: `amendment_context`, `amending_act` (with the act's own effective-date clause), `queue_review` (`WRITE_SAFE`, guarded against verdicts without evidence and unknown ids).
- Runner with fresh-session retries for the canned task-conditions refusal and no retry on `RATE_LIMITED`.
- 13 SDK findings logged with probes and offline repros; 2 new upstream issues confirmed (#1247, #1248) and a fix branch for #1247.
