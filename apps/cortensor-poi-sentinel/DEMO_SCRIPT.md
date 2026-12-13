# Demo Video Script — Cortensor PoI Sentinel (3 Minutes)

**Target Duration:** ~2m 45s (within Hackathon #5's 1–5 minute requirement)  
**Format:** Terminal screen recording + narrated walkthrough

---

## [0:00 – 0:25] Intro & Problem Statement
- **Visual:** Show `README.md` and `docs/SDK_WORKFLOW.md` in editor.
- **Narration:**
  > "Hi! This is **Cortensor PoI Sentinel**, built on the **OpenMinion 0.1.26 Python SDK** for Cortensor Hackathon #5. When running agents against decentralized Cortensor inference endpoints, builders face three recurring risks: leaked keys or disabled security policies in configs, miner output divergence or URN-pending timeouts, and unverified LLM claims. PoI Sentinel audits all three using OpenMinion's tool policy, bounded subagent critic, and streamed approval lifecycle."

## [0:25 – 0:55] Deterministic Config & Secret Hygiene Scan
- **Visual:** Run in terminal:
  ```powershell
  .\.venv\Scripts\cortensor-poi-sentinel.exe scan examples\sample_cortensor_app --json
  ```
- **Narration:**
  > "First, `scan` checks `.env`, `agents.json`, and `pyproject.toml`. On our clean sample app it reports zero issues. On misconfigured repos it catches `OPENMINION_DISABLE_SECURITY_POLICY=true`, hardcoded keys (redacted inline), legacy `/api/v1/` URLs, and OpenMinion's `api_mode='auto'` `/chat/completions` routing trap."

## [0:55 – 1:40] Full OpenMinion Agent + Subagent Critic + Gated Write (`--offline-mock`)
- **Visual:** Run in terminal:
  ```powershell
  .\.venv\Scripts\cortensor-poi-sentinel.exe audit examples\sample_cortensor_app --offline-mock --write-report --allow-write
  ```
- **Narration:**
  > "Next, `audit --offline-mock` launches an in-process Mock Cortensor Router speaking both `/api/v2/completions` and `/v1/chat/completions`. Our sentinel probes both endpoints to compute PoI consensus (`agreement_ratio: 1.0`, median/p95 latency), runs the primary `Agent` with `output_type=PoIAuditVerdict`, spawns an isolated `subagent` (`poi-critic`) to verify metrics against `EvidenceLedger` (`grounded: true`), and gates `write_audit_report` behind `approval_callback`."

## [1:40 – 2:15] Streamed `APIRuntime.submit_turn()` & `openminion.turn-stream.v1`
- **Visual:** Run in terminal:
  ```powershell
  .\.venv\Scripts\cortensor-poi-sentinel.exe stream-demo
  ```
- **Narration:**
  > "`stream-demo` exercises `APIRuntime.submit_turn()` with an `idempotency_key`. You can see every `openminion.turn-stream.v1` chunk with monotonic sequence numbers, the runtime pausing at `approval` phase `requested`, our handler calling `resolve_approval(..., decision='allow_once')`, and the tool completing cleanly."

## [2:15 – 2:45] Test Suite & Actionable SDK Feedback
- **Visual:** Run in terminal and briefly scroll `PRODUCT_FEEDBACK.md`:
  ```powershell
  .\.venv\Scripts\python.exe -m pytest -v
  ```
- **Narration:**
  > "All 15 unit, OpenMinion SDK integration, and regression tests pass offline with zero API keys. We also documented 4 reproducible OpenMinion 0.1.26 SDK findings in `PRODUCT_FEEDBACK.md` with standalone repro tests in `tests/test_sdk_findings_repro.py`. Thanks for watching!"
