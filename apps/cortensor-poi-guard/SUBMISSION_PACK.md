# Cortensor Hackathon #5 — Ready-to-Paste Submission Pack

> **Event:** Cortensor Hackathon #5 (Mainnet Full Alpha · OpenMinion 0.1 Python SDK Builder Round)  
> **DoraHacks URL:** https://dorahacks.io/hackathon/2418/detail  
> **Community PR Repo:** https://github.com/cortensor/community-projects  
> **Deadline:** December 18, 2026, 23:59 UTC

---

## 1. DoraHacks Project Title (Copy-Paste)

```text
Cortensor Proof-of-Inference Guard — Multi-Node Consensus & Release-Gate Agent on OpenMinion 0.1 SDK
```

## 2. Short Tagline / Summary (<= 220 chars)

```text
An OpenMinion 0.1.26 release-guard agent that probes Cortensor sessions, scores Byzantine-resilient Proof-of-Inference consensus & P95 latency, delegates drift forensics via Handoff/subagent, and gates releases with action_policy.
```

## 3. GitHub Repository Description

```text
Proof-of-Inference (PoI) multi-node verification & release-guard agent built natively on OpenMinion 0.1.26 Python SDK + Cortensor Router v2 / Portal, with interactive FastAPI telemetry dashboard, local zero-credential simulator, and 7 reproducible SDK findings.
```

## 4. Technical Writeup (Paste into DoraHacks Project Description)

```markdown
### Problem
When engineering teams run release audits, database migration checks, or automated incident workflows on decentralized AI inference networks, relying on a single miner node introduces silent failure modes: semantic drift, Byzantine/hallucinating miners, pending off-chain URN settlements, saturated sessions, and tail-latency SLA breaches.

### Solution: Cortensor Proof-of-Inference Guard
**Cortensor PoI Guard** is a repeatable, production-structured release-verification agent built natively on **OpenMinion 0.1.26 (`openminion`)** and **Cortensor Router v2 / Portal**.

For every release candidate, the OpenMinion orchestrator (`Agent[str, ReleaseGuardVerdict]`) executes a five-stage pipeline:
1. **Multi-Session Cortensor Probe (`@tool`, `min_scope="READ_ONLY"`)** — Invokes OpenMinion's real `CortensorProvider` across a pool of Cortensor sessions (`/api/v2/completions` or Portal `/v1/chat/completions`), capturing real latencies, token usage, estimated costs, off-chain URN retry recoveries, and session-pool failover events.
2. **Byzantine-Resilient PoI Consensus Scoring (`@tool`, `min_scope="READ_ONLY"`)** — Scores all session pairs using hybrid lexical Jaccard + bigram cosine + flattened JSON structural agreement. Uses upper-half cluster peer support so a single rogue miner in a 3-node quorum is surgically isolated without falsely flagging the honest majority.
3. **Bounded Forensic Delegation (`openminion.subagent` + `openminion.Handoff`)** — On Byzantine drift, quorum failure, URN retry recovery, or SLA P95 latency skew (>900ms), delegates root-cause triage to an isolated `ForensicSubagent` (`SubagentRunContext`, `timeout_seconds=30`, typed `ForensicFinding` handback).
4. **Portable Memory & Session Continuity (`@tool`, `min_scope="WRITE_SAFE"`)** — Archives audits into OpenMinion's canonical `MemoryBundle` (`memory_bundle.v1`) and supports multi-turn SQLite session follow-ups (`resume=True`).
5. **Policy-Gated Promotion (`@tool`, `dangerous=True`)** — Routes irreversible release promotion through OpenMinion's `action_policy` and `approval_callback`, enforcing automatic denial on quorum failure, Byzantine outliers, SLA breach, or explicit operator rejection.

### Zero-Credential Reproducibility + Live Mode
To make judging effortless, `cortensor-poi-guard` ships an embedded local HTTP Cortensor Router v2 & Portal simulator (`demo` mode) that speaks the exact `/api/v2/completions` and `/v1/chat/completions` wire contracts — meaning **every line of OpenMinion 0.1.26 runs unmodified over real HTTP** across 5 built-in scenarios (`healthy_quorum`, `byzantine_drift`, `urn_retry_recovery`, `session_failover`, `latency_degradation`). Flipping `POI_GUARD_MODE=live` in `.env` connects the exact same agent directly to a live Cortensor Router node or Cortensor Portal (e.g. Gemma / gpt-oss-20b).

### OpenMinion 0.1.26 Building-Block Findings (7 Reproducible Reports)
Our repository includes a full [`SDK_FEEDBACK_REPORT.md`](./SDK_FEEDBACK_REPORT.md) with file/line pointers, reproducers, workarounds, and fix proposals:
- **OM-01 (High):** `ProviderHTTPClient` (`transport/client.py:86`) fails with HTTP 502 against `127.0.0.1` local routers on Windows machines with a system proxy because `httpx.Client(trust_env=True)` ignores Windows `ProxyOverride`.
- **OM-02 (High):** Denying a `dangerous=True` tool in `approval_callback` short-circuits with raw prose and raises `AgentOutputValidationError` on typed `Agent(output_type=BaseModel)` agents.
- **OM-03 (Medium):** `APIRuntime.close()` leaks a SQLite handle on `.openminion/state/brain/sessions.db` on Windows (`WinError 32`).
- **OM-04 (Medium):** `TOOL_MESSAGE_STRING_LIMIT = 1200` silently truncates JSON tool return payloads mid-object.
- **OM-05..07 (Low):** `Handoff` hardcodes `WRITE_SAFE` on read-only subagents; `APIRuntime` registers all 106 built-in tools & 4+ LLM passes for embedded agents (plus `CortensorProvider` missing package re-export); spurious `context selection credit failed` warnings on fresh sessions.
```

---

## 5. `cortensor/community-projects` Pull Request Template

- **Suggested Folder:** `apps/cortensor-poi-guard/`
- **Branch Name:** `feat/hackathon5-cortensor-poi-guard`
- **PR Title:** `[Hackathon #5] Add cortensor-poi-guard (OpenMinion 0.1.26 PoI Consensus & Release-Guard Agent)`
- **Entry to append to root `PROJECTS.yml`:**

```yaml
  - name: cortensor-poi-guard
    category: apps
    path: apps/cortensor-poi-guard
    description: Proof-of-Inference (PoI) multi-node verification & release-guard agent built on OpenMinion 0.1.26 SDK and Cortensor Router/Portal.
    hackathon: "Hackathon #5"
    sdk: "openminion==0.1.26"
    status: active
```

---

## 6. 2-Minute Demo Video Script (120 Seconds)

- **0:00 – 0:20 | Intro & Problem:**
  - Show the running Web Dashboard (`http://127.0.0.1:8765`).
  - *"Hi Cortensor judges! I built **Cortensor Proof-of-Inference Guard** on the **OpenMinion 0.1.26 Python SDK** to stop single-node hallucination, Byzantine miner drift, and latency spikes from sneaking past AI release gates."*
- **0:20 – 0:50 | Live Scenario 1 (`healthy_quorum`) & Permission Policy:**
  - Click **Healthy 3-Node Consensus Quorum** -> **Run OpenMinion PoI Verification**.
  - Point out: 3 Cortensor sessions probed via real `CortensorProvider`, PoI consensus ~88.8%, 0 outliers, OpenMinion `action_policy` auto-allowed `READ_ONLY` probes and approved `dangerous=True` `promote_release_gate`, returning typed `APPROVE_RELEASE`.
  - Uncheck **Approve Dangerous Promotion Gate** and re-run -> show OpenMinion `approval_callback` blocking promotion (`HOLD_FOR_REVIEW`).
- **0:50 – 1:25 | Live Scenario 2 (`byzantine_drift`) + Handoff Subagent:**
  - Select **Byzantine Miner Drift & Forensic Handoff** -> click Run.
  - Highlight `miner-cortensor-rogue-103` isolated in crimson (`BYZANTINE OUTLIER`) while honest nodes 101 & 102 keep high support; show the **Delegated OpenMinion ForensicSubagent Finding** triggered via real `Handoff -> subagent`; show `promote_release_gate` automatically denied (`BLOCK_RELEASE`).
- **1:25 – 1:45 | Resilience (`urn_retry_recovery` / `session_failover`) + Diagnostics & Memory:**
  - Briefly click **Session Resume Follow-up**, then open **OpenMinion Runtime Diagnostics** (`runtime_posture`, 106 built-in tools, persisted SQLite sessions) and **MemoryBundle Store** (`memory_bundle.v1`).
- **1:45 – 2:00 | OpenMinion 0.1.26 SDK Findings & Test Suite:**
  - Open the **Hackathon #5 SDK Findings** tab (OM-01 Windows loopback proxy 502, OM-02 `approval_callback` + typed `output_type`, OM-03 Windows SQLite handle leak) and flash terminal running `pytest -v` (17/17 passing).
  - *"Zero-credential reproducible out of the box, ready for live Cortensor Portal/Router via `.env`. Thanks!"*
