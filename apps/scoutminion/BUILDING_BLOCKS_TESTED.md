# Building Blocks Tested

| Block | How ScoutMinion uses it | Verdict |
|---|---|---|
| Agent execution | Coordinator + extractor runs, CLI entry point | Works |
| Models | Custom OpenAI-compatible endpoint (two gateways tested) | Works, gateway behaviour varies wildly (Findings 4–5) |
| Tools | `@tool fetch_listing` (fixtures + allowlisted fetch) | Works |
| Permissions | `approval_callback` enforcing the fetch allowlist | Works; required for headless runs (Finding 2) |
| Delegation | `subagent()` extractors with typed output + timeout | Works with a fresh parent per source (Finding 3) |
| Structured output | `output_type=ListingEntry` (pydantic) | Fragile with open-weight models (Finding 6) |
| Sessions | Per-extractor session ids; resumable coordinator sessions | Works |
| Memory | Persistent seen-store + criteria profile across runs | Works (app-level, on SDK sessions) |
| Diagnostics | Per-run JSON report incl. failure raw-text dumps | Works; `raw_text` on validation errors is genuinely useful |
