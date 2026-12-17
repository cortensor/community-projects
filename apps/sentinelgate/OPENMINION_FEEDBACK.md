# OpenMinion 0.1.27 Field Report & Builder Feedback

*Recorded during Cortensor Hackathon #5 while building **SentinelGate** on Windows 11 + Python 3.15.3 with `openminion 0.1.27` (source checkout).*

---

## 1. What Worked Great

1. **Clean, Predictable Public Import Surface (`openminion` & `openminion.api`):**
   - `APIRuntime`, `Agent`, `Handoff`, `subagent`, `@tool`, `ProviderError`, `TurnTimeoutError`, and `AgentOutputValidationError` matched `API_COMPATIBILITY.md` and `examples/sdk/` without undocumented surprises.
2. **Python 3.15.3 + Windows Compatibility:**
   - Editable install (`pip install -e .`) built and ran cleanly on Python 3.15.3 (64-bit Windows) with `sophiagraph 0.0.12`, `pydantic 2.14.4`, `aiosqlite 0.22.1`, and `alembic 1.18.4`. All 16 SQLite migrations applied cleanly via `openminion doctor --json`.
3. **Provider-Neutral Application Code:**
   - Switching between `echo`, `ollama`, `openrouter`, and `cortensor-portal` requires zero code changes in `SentinelGateEngine`—only `openminion setup --provider <name> --model <id> --no-chat`.
4. **Scoped Tools (`@tool(min_scope="READ_ONLY" | "WRITE_SAFE")`) + `approval_callback`:**
   - Separating deterministic read-only scanners from write-side remediation patch staging maps directly to real DevSecOps governance. Wiring `approval_callback` to a `threading.Event` made live browser-based **Allow Once / Deny** modals work cleanly over FastAPI SSE.

---

## 2. Friction Points & Concrete Improvement Recommendations

### A. Cold-Start `APIRuntime` Latency (~15–20s per new instance on Windows)
- **Observation:** Every call to `APIRuntime.from_config_path()` activates all **106 built-in tool registrars** (Browser/Playwright, K8s, GWS, Firecrawl, Tavily, etc.) and runs Alembic SQLite initialization. On Windows, a fresh `APIRuntime` cold boot took ~15–20s.
- **Our Workaround:** We refactored `SentinelGateEngine` to lazily initialize and share **one persistent `APIRuntime`** across turns (mirroring `examples/sdk/application_runtime.py`), which eliminated repeated cold starts.
- **Recommendation:** Add a lightweight SDK bootstrap option such as `APIRuntime.from_config_path(..., load_builtin_tools=False)` or `tool_families=["core"]` for embedded Python apps that supply their own `@tool` functions. This would drop cold-start latency from ~15s to <1s.

### B. `AgentOutputValidationError` Self-Repair Option for Small / Open-Weight Models
- **Observation:** `Agent(output_type=ReleaseVerdict)` reliably raises `AgentOutputValidationError` when a model wraps JSON in extra markdown or misses a field (and immediately on `echo` provider).
- **Recommendation:** Consider an optional `output_repair_retries: int = 0` parameter on `Agent` so developers targeting smaller local or decentralized models (e.g., Gemma / Qwen 3B–27B on Cortensor) can opt into one automatic schema-feedback retry before falling back to application guards.

### C. `openminion doctor --json` Noise for Pure SDK Apps
- **Observation:** `openminion doctor --json` produces ~7,000 lines of detailed diagnostics (very thorough!), and emits a `WARN` for `identity.bundle` when no IdentityCtl profile has been created.
- **Recommendation:** Add a `--summary` flag for CI/hackathon quick checks, and downgrade missing `identity.bundle` to `INFO` when running in minimal SDK/embedded mode.

### D. Echo Provider & `forced_tools` Transparency
- **Observation:** When testing offline with `--provider echo`, `forced_tools` does not execute custom Python `@tool` callbacks before returning, which is understandable for a pure echo transport.
- **Recommendation:** Document explicitly in `examples/sdk/tool_agent.py` whether `echo` executes `forced_tools` or bypasses tool invocation, or provide a deterministic `mock-tool` test provider for CI suites.
