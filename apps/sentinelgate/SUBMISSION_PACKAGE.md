# Cortensor Hackathon #5 — Ready-to-Submit Package (SentinelGate)

---

## 1. DoraHacks BUIDL Title & Tagline

* **Title:** `SentinelGate — Governed Multi-Agent Release & Security Gatekeeper on OpenMinion 0.1`
* **One-Line Tagline:** `Local-first, provider-neutral multi-agent DevSecOps gatekeeper exercising all 10 OpenMinion 0.1 primitives: scoped @tool scanners, subagent() threat synthesis, Pydantic verdicts, live WRITE_SAFE human approval handoffs, and durable SQLite sessions.`

---

## 2. DoraHacks BUIDL Description (Copy & Paste)

### Problem
AI coding assistants accelerate PR velocity, but shipping unverified diffs—hardcoded keys, SQL injection, privileged `:latest` containers, or destructive `DROP TABLE` migrations—breaks production. Pure LLM code reviewers hallucinate findings, bypass human sign-off on write actions, and leave no auditable trace.

### Solution — SentinelGate on OpenMinion 0.1
**SentinelGate** is a governed, local-first multi-agent release gatekeeper built directly on the **OpenMinion 0.1 Python SDK (`openminion 0.1.27`)**. It combines deterministic Python security/IaC/migration analyzers with OpenMinion's multi-agent orchestration, permission scopes, and live human-in-the-loop approval gates:

1. **Shared `APIRuntime` + Scoped `READ_ONLY` Tools:** Four deterministic `@tool(min_scope="READ_ONLY", idempotent=True)` analyzers scan PR diffs, Python/SQL code, Dockerfiles, and Kubernetes manifests for leaked secrets, SQLi/`shell=True`, privileged pods, and destructive DDL.
2. **Bounded `subagent()` Delegation:** A `security_researcher` subagent synthesizes blast-radius threat briefs with explicit turn timeouts.
3. **Strict Pydantic `ReleaseVerdict` (`output_type`):** Produces typed `APPROVE`, `REQUIRE_HUMAN_APPROVAL`, or `BLOCK` verdicts with `AgentOutputValidationError` grounding guards so an LLM can never downgrade a deterministic `BLOCK`.
4. **Live `WRITE_SAFE` Human Approval Gate (`Handoff` + `approval_callback`):** Before `remediation_engineer` can stage a patch artifact (`@tool(min_scope="WRITE_SAFE")`), the agent pauses and prompts the operator in real time via a browser modal (or CLI) for single-use `allow_once` vs fail-closed `deny`.
5. **Durable SQLite Sessions & Live SSE Trace Inspector:** Every run persists its `session_id` for follow-up Q&A and streams millisecond-level telemetry to an interactive Mission Control web dashboard.
6. **Spec-Compliant OpenMinion Skill & Builder Field Report:** Includes `skills/sentinelgate-release-audit/SKILL.md`, a reproducible evaluation benchmark (`eval_benchmark.py`), and `OPENMINION_FEEDBACK.md` documenting concrete OpenMinion 0.1.27 DX findings on Windows + Python 3.15.

---

## 3. GitHub Pull Request Template (for `cortensor/community-projects`)

```markdown
## Cortensor Hackathon #5 Submission — SentinelGate (OpenMinion 0.1)

- **Project Name:** SentinelGate — Governed Multi-Agent Release & Security Gatekeeper
- **Public Repository:** <YOUR_GITHUB_REPO_URL>
- **Demo Video (2-3 min):** <YOUR_YOUTUBE_OR_LOOM_URL>
- **OpenMinion Version Tested:** `openminion 0.1.27` (Python 3.15.3, Windows 11)
- **Provider(s) Tested:** `openrouter` (`google/gemma-3-27b-it:free`), `echo` (offline CI smoke); provider-neutral for `cortensor-portal` & `ollama`

### OpenMinion 0.1 Building Blocks Exercised
- [x] Shared `APIRuntime` & `Agent`
- [x] Scoped `@tool` (`READ_ONLY` deterministic scanners + `WRITE_SAFE` remediation stager)
- [x] Bounded `subagent()` (`security_researcher`)
- [x] Peer `Handoff` (`release_commander` -> `remediation_engineer`)
- [x] Live Operator `approval_callback` (`allow_once` vs `deny`)
- [x] Typed Pydantic `output_type=ReleaseVerdict` + `AgentOutputValidationError` handling
- [x] Durable SQLite `session_id` follow-up turns
- [x] OpenMinion Skill (`skills/sentinelgate-release-audit/SKILL.md`)
- [x] Reproducible Diagnostics (`eval_benchmark.py`, `openminion doctor --json`, `pytest`)
- [x] Honest Builder Feedback (`OPENMINION_FEEDBACK.md`)
```

---

## 4. 2-Minute Winning Demo Video Script (Record with OBS / Loom / Game Bar)

* **[0:00–0:20] Hook & Architecture:** Open `http://127.0.0.1:8080`. Show the header pill (`OpenMinion 0.1.27` + `openrouter · google/gemma-3-27b-it:free`). Say: *"SentinelGate is a governed multi-agent release gatekeeper built on OpenMinion 0.1—exercising all 10 SDK primitives with zero wrapper fluff."*
* **[0:20–0:55] 10-Second Jaw-Drop (Live Interactive Approval Gate):** Click **Release v2.14: Prod DB Migration (Approval Gate)** → keep **Interactive Human Approval** selected → click **Run OpenMinion Audit**. Point out the live SSE trace streaming `READ_ONLY` scanners → `subagent(security_researcher)` → Pydantic `ReleaseVerdict` (`REQUIRE_HUMAN_APPROVAL`, Risk 45/100) → **boom, the agent pauses and pops the live `WRITE_SAFE` Human Approval Modal!** Click **Allow Once (Stage Patch)** and show the staged remediation artifact appear immediately.
* **[0:55–1:25] Critical Block + Durable Session:** Click **PR #482: Secret Leak + SQLi + Privileged Pod** → switch gate to **Auto deny** → click **Run OpenMinion Audit**. Show `BLOCK` (Risk 100/100) catching the Stripe key, SQLi, `shell=True`, and privileged `:latest` pod, while `deny` blocks the `WRITE_SAFE` tool. Then type *"What is the #1 fix before deploy?"* in **Durable Session Follow-Up** to prove SQLite `session_id` continuity.
* **[1:25–1:55] Under the Hood & Reproducible Proof:** Click **Under the Hood** drawer to show live `eval_benchmark.py` metrics (100% gate accuracy, Deny enforced, Session continuity PASS, p50 latency). Mention `OPENMINION_FEEDBACK.md` and the 1-command `start_sentinelgate.ps1` setup.
* **[1:55–2:10] Close:** *"SentinelGate proves OpenMinion 0.1 can power real, auditable, human-governed DevSecOps pipelines today. Repo, skill, benchmark, and SDK field report are all linked below."*
