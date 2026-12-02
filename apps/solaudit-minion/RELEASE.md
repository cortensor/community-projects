# Release Notes — SolAuditMinion

## v0.1.0 (2026-12-02)

Initial launch release for **Cortensor Hackathon #5** built natively on `openminion==0.1.24`.

### Highlights
- **6-Stage OpenMinion 0.1.24 Security Pre-Triage Pipeline:** Coordinator `Agent` (`READ_ONLY` `@tool`s + `forced_tools`), bounded specialist `subagent()` (`output_type=AuditVerdict`), deterministic grounding guard, fail-closed single-use `SolAuditApprovalGate` (`DENY` / `ALLOW_ONCE` / replay rejection / destructive block), `APIRuntime.submit_turn()` streaming, and portable `MemoryBundle` cross-run Remediation Delta.
- **Included Cortensor Vault Fixtures:** `samples/CortensorStakingVault_v1.sol` (vulnerable baseline) and `samples/CortensorStakingVault_v2_fixed.sol` (partial fix demonstrating `4 FIXED, 1 PERSISTING, 0 NEW` delta).
- **Zero-Key Reproducibility + Live `$0` OpenRouter Verification:** 1-command `python run_demo.py` offline loopback HTTP mode (`examples/offline_demo/`) plus fresh live OpenRouter execution receipt (`examples/live_openrouter/`, `nvidia/nemotron-3.5-lightning:free`, `HTTP 200`) and drop-in support for `cortensor`, `ollama`, and `openai` via secret-free `api_key_env` configs.
- **Test, Diagnostics & Upstream Engineering Evidence:** `14/14` `pytest` tests passing, `openminion doctor` clean (`ok=20 warn=6 fail=0, critical=0`), upstream `openminion/openminion` Issues `#917` & `#918` (assigned to `@ngominhtam1998` by `@wireindevice`) → merge-ready PRs `#920` (`150 passed + 36 subtests`) & `#919` (`129 passed`), and private security advisory `GHSA-jm47-pq7f-v8f9`.
- **Broadcast Demo & Cover Assets:** Attached `solaudit_minion_demo_1080p.mp4` (`1920×1080`, `30fps`, `-14 LUFS`) with interactive GitHub Pages player at https://ngominhtam1998.github.io/solaudit-minion/.
