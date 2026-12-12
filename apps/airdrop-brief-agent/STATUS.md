# Project Status

- **Version:** `v0.1.0`
- **Target Runtime:** `openminion==0.1.26` (Python `>=3.11`)
- **License:** Apache-2.0
- **Source repo:** https://github.com/Surajss11/cortensor-airdrop-brief-agent

## Current Scope

- Read-only `research_campaign` tool (HTTPS GET with size and time limits plus a deterministic red-flag, reward and deadline scan), forced with `forced_tools`.
- `CampaignBrief` Pydantic `output_type` with a lenient model and a one-shot JSON repair agent for small local models.
- Reviewer `subagent` that checks every claim against the fetched evidence.
- Approval-gated tracker write (`save_to_tracker`, `dangerous=True`, human `approval_callback` or `--yes`).
- Stable `session_id` per campaign URL, optional `--session-tag`.
- Offline `pytest` suite: 10 tests, no model or network, all passing on `openminion==0.1.26`.
- Recorded demo of a real model-backed run in `demo/`.

## Roadmap

- Use a different or larger reviewer model (for example Cortensor Portal) when available.
- Batch digest across many campaign URLs.

## Known Issues & Environment Notes

- CPU-hosted Ollama models need a longer provider timeout than the 60 s that `openminion setup` writes (see `findings/BUG_REPORTS.md`).
- The same small 3B model for analyst and reviewer can miss omissions; in the recorded demo the brief reported only the 1st-place prize as the reward. A deterministic reward scan in the evidence reduces this.
- Cortensor Portal provider is configured but was not tested live (needs a `CORTENSOR_API_KEY`).
