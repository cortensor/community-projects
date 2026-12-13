# Project Status — Cortensor Proof-of-Inference Guard

- **Current Version:** `0.1.0`
- **Hackathon:** Cortensor Hackathon #5 (DoraHacks #2418)
- **OpenMinion SDK Tested:** `openminion==0.1.26` (Python 3.13.7, Windows 11)
- **Build & Test Health:** Ready for submission (local zero-credential Demo Mode + Live Cortensor Router v2 / Portal support)

## Implemented Features
- [x] Real OpenMinion 0.1.26 `APIRuntime`, `OpenMinionConfig`, and typed `Agent[str, ReleaseGuardVerdict]`
- [x] Multi-session fan-out using real OpenMinion `CortensorProvider` (`/api/v2/completions` & `/v1/chat/completions`)
- [x] Byzantine-resilient Proof-of-Inference (PoI) consensus scoring (lexical Jaccard + bigram cosine + JSON structural agreement)
- [x] Latency P50/P95, token usage, estimated USD cost, off-chain URN retry, and session-pool failover telemetry
- [x] Four custom `@openminion.tool` functions spanning `READ_ONLY`, `WRITE_SAFE`, and `dangerous=True` with `approval_callback`
- [x] Multi-agent delegation via `openminion.subagent` + `openminion.Handoff` (`ForensicSubagent`)
- [x] Multi-turn session resume (`resume=True`), portable `MemoryBundle` export, reusable `SKILL.md`, and live runtime diagnostics
- [x] FastAPI Web Dashboard + Rich Typer CLI + embedded local Cortensor Router v2 simulator
- [x] Comprehensive `pytest` suite & 7 reproducible OpenMinion 0.1.26 SDK findings (`SDK_FEEDBACK_REPORT.md`)

## Known Upstream OpenMinion 0.1.26 Issues (Workarounds Applied)
- **OM-01:** Loopback `127.0.0.1` proxy 502 on Windows (`NO_PROXY` workaround active)
- **OM-02:** `AgentOutputValidationError` when `approval_callback` returns `False` on typed agents (graceful policy recovery active)
- **OM-03:** Windows `sessions.db` handle leak on `APIRuntime.close()` (`ignore_cleanup_errors=True` in temp dirs)
- **OM-04:** 1200-char `TOOL_MESSAGE_STRING_LIMIT` truncation (compact tool summaries returned to LLM)

## Roadmap
- [ ] Add optional Prometheus `/metrics` endpoint for CI/CD Grafana integration
- [ ] Add live Gemma-3-27B vs gpt-oss-20b cross-model consensus benchmarks on Cortensor Portal
- [ ] Upstream PRs to `openminion/openminion` fixing OM-01 and OM-02
