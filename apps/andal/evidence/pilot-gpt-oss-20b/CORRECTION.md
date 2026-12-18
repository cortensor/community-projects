# Correction

**2026-12-19:** the raw `subagent` row is not raw

Before commit `bf8c155`, the bench's `subagent` task started its child agent without a model, so the child ran on the andal arm even in the raw column (WHAT_WE_LEARNED.md, finding 31). In this run the raw arm passed `subagent` 1/1. Those passes may have been helped by Andal, so the raw total here may be too high by up to 1 task. The andal column and every per-call number (ledger, delivered calls, repairs) are unaffected. The fixed bench was checked with a raw-only run: all child calls went to `raw/<model>`.
