# What We Learned — Cortensor Hackathon #5

1. **Deterministic Evidence Ledger + Critic Subagent Prevents Hallucinated Audits:**
   Running pure-Python hygiene scanning and `httpx` PoI consensus probing into a shared `EvidenceLedger` before asking the model for `PoIAuditVerdict`, and then verifying claimed counts in an isolated read-only `subagent("poi-critic")`, makes numeric drift immediately detectable (`verify_evidence_claims`).
2. **OpenMinion's `BrainRunner` Multi-Phase Architecture Needs Explicit Mock Support:**
   During a single `Agent.run()`, OpenMinion invokes multiple structured internal phases (`UserMessageCandidateReport`, `FreshnessContract`, `FinalizationStatus`, `ClosureJudgment`) via a `submit_output` tool contract. Understanding those phases let us build `MockCortensorRouter` so the full `CortensorProvider` + `BrainRunner` stack runs offline with zero API keys.
3. **Inline Secret Redaction Must Happen at Tool Boundaries:**
   Redacting `sk-`, `cor_`, `Bearer`, and `*_API_KEY` values inside `scanner.py` and `write_audit_report` guarantees secrets never leak into model prompts, telemetry, or exported Markdown reports.
4. **Explicit `api_mode` Prevents Cortensor Routing Traps:**
   In OpenMinion `0.1.26`, leaving `api_mode="auto"` when `base_url` points to `/v1/chat/completions` triggers `cortensor_completion` mode due to `endswith("/completions")`. Setting `api_mode="openai_chat"` explicitly (and flagging `auto` + `/chat/completions` in our hygiene scanner) protects downstream builders.
5. **Action Policy & `idempotency_key` Make Mutating Agents Safe by Default:**
   Decorating `write_audit_report` with `@tool(min_scope="WRITE_SAFE", idempotent=False)` automatically enforces operator confirmation on both `Agent.run(..., approval_callback=...)` and `APIRuntime.submit_turn()` without custom permission boilerplate.
6. **Real-Model Ollama Tool Calling Needs `tool_call_strategy="native"` & Explicit User-Turn Schema Guidance:**
   In OpenMinion `0.1.26`, `OllamaProvider` defaults to `tool_call_strategy="fallback"`, which omits `tools` payloads and caused `qwen2.5:7b` to miss `write_audit_report` and hallucinate paths (which `poi-critic` caught via `grounded: false`!). Setting `tool_call_strategy="native"` and reinforcing the Pydantic JSON key contract in both `instructions` and the user prompt enabled `ollama/qwen2.5:14b` to pass all 3 stages (`poi-sentinel`, `poi-critic` `grounded: true`, and `poi-reporter` disk write) cleanly in `43.59s`.
