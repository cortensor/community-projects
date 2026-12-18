# Research notes — 2026-12-18

## Official rules (fetched)
- [Cortensor Hackathon #5 rules](https://docs.cortensor.network/community-and-ecosystem/hackathon/hackathon-5.md): build a small working agent with OpenMinion 0.1 Python SDK; one useful repeatable workflow; real model-backed run in a 1–5 minute video; PR to the dedicated hackathon repository with README, SDK workflow note, Building Blocks Tested and What We Learned.
- Judging weights: working functionality 25%, meaningful SDK usage 20%, reproducibility/demo 20%, building-block findings 25%, relevance to Cortensor builder workflows 10%.
- DoraHacks page says deadline 2026-12-19 15:59 UTC+8; converted and shown as Sat 19 Dec 1:29 PM IST. Official docs say build period ends 18 Dec PT, so treat 19 Dec 1:29 PM IST as the hard cutoff and file early.
- Submission repository found from 176 Hackathon #5 PRs: [cortensor/community-projects](https://github.com/cortensor/community-projects), apps under `apps/<name>/`, with README, PROJECTS.yml entry and required notes.

## OpenMinion repo facts (fetched from source)
- Public SDK at 0.1.27, Python 3.11+, Apache-2.0 runtime.
- Public root exports include `Agent`, `AgentRunResult`, `MemoryBundle`, `ProviderError`, `TurnTimeoutError`, `tool`, `subagent`.
- `@tool(min_scope="READ_ONLY", idempotent=True)` declares a read that runs without confirmation; a bare `@tool` is a write requiring confirmation by default.
- `Agent.run(..., approval_callback=...)` receives confirmations before tool execution; without a callback the run ends with `policy_confirmation_prompt`.
- `output_type=<Pydantic BaseModel>` validates the final answer; `forced_tools` forces at least one tool call.
- Sessions are durable; `sessions timeline <id>` prints a payload-free chronology. `openminion doctor` checks configuration/provider.
- Open issues already report rough edges in skills (#1184/#1187), Ollama prefix handling (#1193), sessions list counts (#1198), sessions continue (#1197), provider-prefixed model retries (#1193), etc. Our project reports only what it actually exercises.

## Near-twin search
Searched all open Hackathon #5 PRs in cortensor/community-projects (176 at the time of check). No GST / GSTR-2B / ITC / purchase-register entry. Closest structural entries:
- [#263 shift-handover-agent](https://github.com/cortensor/community-projects/pull/263) — deterministic CSV shift brief.
- [#225 promise-ledger](https://github.com/cortensor/community-projects/pull/225) — approval-gated commitments and memory.
- [#176 scope-audit](https://github.com/cortensor/community-projects/pull/176) — checks tool-declaration vs code effects.
- [#221 minionqa](https://github.com/cortensor/community-projects/pull/221), [#217 minionprobe](https://github.com/cortensor/community-projects/pull/217) — SDK test harnesses.
Enforced differences: real Indian accounting domain, hard exact-vs-suggestion tiers, and a deterministic false-ITC blocker before any model suggestion can be claimed.

## User problem evidence (opened)
- [india-compliance #5278](https://github.com/resilient-tech/india-compliance/issues/5278) — ₹1 hard-coded tolerance; asks to keep exact strict and relax suggested matching.
- [india-compliance #4642](https://github.com/resilient-tech/india-compliance/issues/4642) — different invoice numbers incorrectly allocated as matched.
- [india-compliance #4843](https://github.com/resilient-tech/india-compliance/issues/4843) — valid purchase invoice flagged missing in PI.

## Data-shape sources
- [public Sandbox GSTR-2B sample](https://in-co-sandbox-gst-test-storage.s3.ap-south-1.amazonaws.com/gstr-2b-reconciliation/gstr-2b.json) — real portal-shaped JSON with `data.docdata.b2b[].inv[]` and item tax rows. Used only to shape fields; not committed.
- [india-compliance GSTR-2B parser](https://github.com/resilient-tech/india-compliance/blob/develop/india_compliance/gst_india/utils/gstr_2/gstr_2b.py) — supports B2B, B2BA, CDNR, imports, ISD; our v1 intentionally supports only B2B.
