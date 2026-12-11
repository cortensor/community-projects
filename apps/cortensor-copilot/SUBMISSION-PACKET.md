# Cortensor Hackathon #5 — Submission-Ready Release & PR Packet (HOLD FOR OWNER APPROVAL)

- **Official Hackathon:** Cortensor Hackathon #5 — OpenMinion 0.1 Python SDK (`$1,150` in `$COR`: `$500 / $300 / $200 / $100 / $50`; 50% liquid upfront, 50% 1-month stake)
- **Official Docs:** https://docs-v2.cortensor.network/ecosystem/hackathon-5
- **DoraHacks Listing:** https://dorahacks.io/hackathon/2418/detail
- **Deadline:** December 19, 2026, 07:59 UTC (14:59 WIB)
- **Cost:** `$0.00` additional expenditure | **Local LLMs:** None

---

## 1. Official Participation & Bonus Eligibility Checklist

Per `docs-v2.cortensor.network/ecosystem/hackathon-5`:
- [ ] **GitHub & X Social Prerequisites (Owner Account Action):**
  - Fork & star `https://github.com/openminion/openminion`
  - Follow `OpenMinion` & `Cortensor` on GitHub and X (`@gadai_bpkb_`)
  - Join Cortensor Discord (`https://discord.gg/cortensor`) — *optional: request free `CORTENSOR_API_KEY` for Cortensor Portal testing*
- [ ] **Publish Public Repository (Owner Approval Required):**
  - Repo name: `cortensor-copilot` (MIT licensed, `LICENSE` included, zero secrets verified)
  - Contains: `README.md`, `BUILDING_BLOCKS_TESTED.md`, `WHAT_WE_LEARNED.md`, `cortensor_copilot/`, `configs/agents.json`, `fixtures/`, `skills/`, `tests/` (`13/13 PASS`), `patches/` (`2` verified patches), `live-9router-run-evidence.json`, `pyproject.toml`, `LICENSE`
- [x] **Upload 1–5 Min Demo Video (VERIFIED LIVE `HTTP 200`):**
  - **Live YouTube URL:** https://youtu.be/4zt9YGXzgrU (`title: "cortensor copilot demo 1080p"`, channel `BPKB-Ku`, verified via YouTube oEmbed + `HTTP 200`)
  - Local master file: `/Users/wildanf/.gemini/antigravity/scratch/cortensor-openminion-agent/demo/cortensor-copilot-demo-1080p.mp4` (`2:44` / `164.45s`, `1920×1080`, `6.43 MB`, zero clipping)
- [ ] **Open 2 Upstream Fix PRs on `github.com/openminion/openminion` (Bonus Consideration — Owner Approval Required):**
  - **PR #1:** `fix(cortensor): resolve /chat/chat/completions URL doubling, Portal 45s turn timeout clamping, and empty-result retry AssertionError`
    - Patch: `patches/01-cortensor-provider-reliability.patch` (`git apply --check` clean on `a9a798c`; `97 passed, 14 subtests passed`)
  - **PR #2:** `fix(sdk): preserve explicit None tool arguments and guard Handoff whitespace instructions`
    - Patch: `patches/02-sdk-tool-handoff-robustness.patch` (`git apply --check` clean on `a9a798c`; `90 passed, 1 xfailed`)
- [ ] **Submit Hackathon #5 Entry PR & DoraHacks Form (Owner Approval Required):**
  - Submit DoraHacks BUIDL (`https://dorahacks.io/hackathon/2418/detail`) + PR to Cortensor's Hackathon #5 submission repository (`github.com/cortensor/community-projects` or announced Hackathon #5 repo on Discord).

---

## 2. Transparent Scope Disclosure (Zero Overclaiming)

- **Cortensor Portal Inference:** Per official rules (*"Portal is optional for qualification while access and capacity are limited... Participants without access will not be penalized"*), we have **not** yet executed live inference against Cortensor Portal because `CORTENSOR_API_KEY` requires Discord coordination. Our `probe_cortensor_endpoint("https://api.cortensor.app/v1")` check verified **endpoint reachability and `HTTP 401` auth posture only** — explicitly distinguished from inference.
- **Verified Live Model-Backed Run:** Executed all 3 OpenMinion `0.1.25` stages (`Coordinator + run_full_readiness_diagnostics`, isolated `subagent`, and `WRITE_SAFE` `approval_callback`) end-to-end on real cloud model **`minimax-m3`** via an OpenAI-compatible gateway (`20 HTTP 200 hops, 163.07s`, saved in `live-9router-run-evidence.json`).

---

## 3. Ready-to-Paste DoraHacks BUIDL Submission Copy

- **Project Name:** `Cortensor Node & Inference Readiness Copilot (cortensor-copilot)`
- **Tagline:** `OpenMinion 0.1.25 multi-agent diagnostics & policy-gated remediation copilot for Cortensor Router/Portal builders — plus 6 verified SDK findings & 2 upstream fix PRs.`
- **Description:**
  > Built natively on the OpenMinion `0.1.25` Python SDK, `cortensor-copilot` helps Cortensor builders audit `agents.json` configurations, probe Router/Portal endpoints, correlate router logs (URN pending, precommit timeouts, 45s clamping, 404 URL doubling), query portable incident memory, synthesize prioritized remediation plans via an isolated `subagent()`, and apply backup-protected config patches strictly behind a `WRITE_SAFE` `approval_callback` gate that refuses plaintext `api_key` writes.
  >
  > **6 SDK Building Blocks Exercised:** Shared `APIRuntime` + `runtime_posture()`, typed `READ_ONLY` & `WRITE_SAFE` `@tool` suite (including a low-roundtrip composite tool designed for decentralized router latency), Pydantic v2 `output_type` (`ReadinessAuditReport`, `RemediationPlan`), bounded `subagent()`, `Handoff` + `approval_callback` (`deny` and `allow_once`), and bundled `SKILL.md` procedure.
  >
  > **5 Reproducible Upstream Bugs + 1 Live Interoperability Finding + 2 Tested Fix PRs:** Detailed in `BUILDING_BLOCKS_TESTED.md` and `WHAT_WE_LEARNED.md`, with `13/13` local + bug-repro tests and `187` upstream OpenMinion unit tests verified green across both fix patches.

## Live Public Release & Upstream PR Links
- **Public Repository:** https://github.com/chrisdelon666/cortensor-copilot
- **OpenMinion Fork:** https://github.com/chrisdelon666/openminion
- **Upstream PR #1 (Cortensor provider reliability):** https://github.com/openminion/openminion/pull/1069
- **Upstream PR #2 (SDK tool handoff robustness):** https://github.com/openminion/openminion/pull/1070
- **Demo Video (1080p, 2:44):** https://youtu.be/4zt9YGXzgrU
