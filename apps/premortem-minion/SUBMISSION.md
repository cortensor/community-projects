# Cortensor Hackathon #5 — Ready-to-Paste Submission Kit

## DoraHacks Project Title
**PreMortemMinion: Adversarial 3-Minion Chaos Swarm & OpenMinion 0.1 SDK Stress-Tester**

## Short Tagline
An OpenMinion 0.1 multi-agent swarm that breaks your local API before production does, patches it behind fail-closed approval gates, proves 0 remaining bugs via a bounded subagent, and emits a reproducible OpenMinion SDK findings dossier.

## DoraHacks Project Description (Copy/Paste)

### What It Does
**PreMortemMinion** turns chaos engineering into an autonomous, permission-gated 4-phase OpenMinion workflow:
1. **`SaboteurMinion` (`READ_ONLY` scope):** Safely inspects local target source files via paginated sandboxed reads and generates a structured `ChaosAttackPlan`.
2. **`BreakerMinion` (Approval-gated execution):** Clears OpenMinion's `PolicyCtl` / `approval_callback`, fires real single & concurrent HTTP fault-injection attacks (including multi-threaded TOCTOU race bursts), captures crash proofs (`500` tracebacks, business-logic bypasses, triple-charge races), and persists `CrashEvidence` into a portable OpenMinion `MemoryBundle`.
3. **`SurgeonMinion` (Approval-gated patching):** Reads the `MemoryBundle`, applies minimal surgical patches validated with `ast.parse()` inside an isolated working copy, and spawns a bounded **`ReVerifyBreakerSubagent`** via `openminion.subagent(parent=...)`.
4. **`ReVerifyBreakerSubagent`:** Reloads the newly patched service, re-runs the exact same chaos scenarios, proves `4 vulnerabilities exploited -> 0 remaining after patch`, and emits `PREMORTEM_REPORT.md` + `SDK_STRESS_DOSSIER.json`.

### OpenMinion 0.1 Building Blocks Exercised
- `openminion.APIRuntime` & `ConfigManager`
- `openminion.Agent` with typed `output_type` Pydantic models
- `openminion.tool` (`min_scope="READ_ONLY"`, `dangerous=True, idempotent=False`)
- `openminion.modules.policy` (`PolicyCtl`) & `approval_callback` (fail-closed)
- `openminion.MemoryBundle` serialization
- `openminion.subagent()` & `Handoff` lineage contracts
- `openminion.modules.llm.providers` (`ProviderRegistry` + `--provider cortensor` support)

### Key OpenMinion 0.1.26 Findings Discovered (25% Rubric Highlight)
Building PreMortemMinion uncovered **7 concrete, file-and-line-cited findings** in `openminion==0.1.26` (documented in `SDK_FINDINGS.md`):
1. `Agent()` with no `config_path`/`runtime` raises `ConfigManagerError` (`base/config/manager.py:63`) instead of defaulting to in-memory `OpenMinionConfig`.
2. `subagent(..., memory_posture="read_only_bounded")` raises `ValueError("developer subagent memory grants are not bound in v1")` (`api/handoff.py:292`).
3. `Handoff` (`api/handoff.py:169`) invokes `handoff.target.run(message)` without forwarding the parent turn's `approval_callback`.
4. Shared-runtime `subagent` with `@tool` functions executed nested inside a parent turn raises `RuntimeError: Temporary tool registration in a cross-thread shared-runtime handoff would deadlock` (`modules/tool/registry/__init__.py:98`).
5. `APIRuntime` (`api/core/profiles.py:279`) spawns separate `LLMCTL` instances per `Agent` override instead of reusing `runtime.llm_runtime.client`.
6. `SUPPORTED_PROVIDERS` allow-list (`modules/llm/providers/factory.py:379`) blocks external `llmctl.providers` plugin entry points (`plugins.py:64`).
7. Adaptive `BrainRunner` fires undocumented `submit_output` turns (`FreshnessContract`, `FinalizationStatus`, `ClosureJudgment`) and truncates `ProviderHistoryMessage` tool outputs at ~1,200 chars (`...[truncated]`).

---

## Links & Submission Targets
- **GitHub Repository:** https://github.com/ayodejierioluwa/premortem-minion
- **Demo Video (Loom):** https://www.loom.com/share/2b6281f9f5644442a57526220c51d2a6
- **DoraHacks Event Page:** https://dorahacks.io/hackathon/2418/detail
- **Cortensor Community Projects Repo:** https://github.com/cortensor/community-projects

## `cortensor/community-projects` PR Checklist
1. Fork `https://github.com/cortensor/community-projects`.
2. Copy `/Users/macbook/.gemini/antigravity/scratch/premortem-minion/` (excluding `.venv/`, `demo_output/`, and `demo_video/`) into `apps/premortem-minion/`.
3. Append the contents of `PROJECTS_ENTRY.yml` into root `PROJECTS.yml` (maintainer: `@ayodejierioluwa`).
4. Upload `demo_video/premortem_demo.mp4` to YouTube (Unlisted) or Loom and paste both the GitHub repo URL (`https://github.com/ayodejierioluwa/premortem-minion`) and video link into the DoraHacks submission form (`https://dorahacks.io/hackathon/2418/detail`) and PR description.

