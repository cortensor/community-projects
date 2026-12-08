# What We Learned — Actionable Feedback for OpenMinion & Cortensor

This document captures concrete, evidence-backed engineering lessons from building **SpecDrift (`v0.1.0`)** on **OpenMinion `0.1.25`** and testing multiple live models (`ag/gemini-4-hydrogen-low`, `gemini/gemini-3.5-flash-lite`, `gemini/gemma-4-31b-it`, and open-weight routers).

---

## 1. Validate All Public Portability Boundaries (`MemoryBundle`)
- **Observation:** `openminion.MemoryBundle` is exported at the package top level (`from openminion import MemoryBundle`), making it the natural serialization format for durable CI/CD baselines. However, `MemoryBundle.from_json()` and `export_bundle()` previously coerced arbitrary JSON types (`list("abc")` -> `['a', 'b', 'c']`, `list({"id": "m1"})` -> `['id']`) instead of rejecting malformed payloads with `InvalidArgumentError`.
- **Action Taken:** Filed upstream bug report **[openminion/openminion#1038](https://github.com/openminion/openminion/issues/1038)** and submitted fix **[PR #1039](https://github.com/openminion/openminion/pull/1039)** with 9 new parametrized regression tests (`16/16` passing in `tests/memory/test_public_portability.py`).

## 2. Emit Explicit `"stream": false` on Non-Streaming OpenAI-Compatible Requests
- **Observation:** `src/openminion/modules/llm/providers/openai/adapter.py` sets `"stream": True` in `_openai_stream_payload()` (line 162) but omits `"stream"` completely in the non-streaming request builder (lines 608–626). Several OpenAI-compatible multi-account gateways and local routers default to SSE (`text/event-stream`) when `stream` is omitted, causing OpenMinion to throw `ProviderError: openai response was not valid JSON`.
- **Recommendation:** Set `"stream": False` explicitly in non-streaming OpenAI-compatible payloads so OpenMinion interoperates cleanly out of the box with Cortensor Router, Portal, and local OpenAI-compatible gateways. Until patched upstream, SpecDrift bundles `specdrift.compat_proxy.non_stream_compat_proxy` as a reusable zero-dependency shim.

## 3. Provide a Lightweight Tool-Agent Fast Path Bypassing `task_entry.py`
- **Observation:** During live testing with lightweight/open-weight models (`gemini/gemini-3.5-flash-lite`, `gemini/gemma-4-31b-it`), toolless `subagent(..., output_type=BaseModel)` turns succeeded cleanly on Turn 1, whereas tool-bearing `Agent(..., tools=[...])` runs triggered `ValueError` inside `modules/brain/loop/context/task_entry.py:161–174` before any user `@tool` was invoked, returning `"I could not safely update the task conditions. Please restate the current task and its required conditions."`
- **Recommendation:** Add an opt-in parameter such as `Agent(..., task_entry_mode="direct")` (or automatically fall back to direct tool execution when `forced_tools` is specified) so bounded single-workflow developer agents run reliably on smaller Cortensor-hosted open-weight models like **Gemma 4**.

## 4. Distinguish `respond_kind="clarify"` from JSON Schema Failures in `Agent._coerce_output()`
- **Observation:** When a turn finishes with a policy/clarify message (prefixed by `<agent_id>: `), `Agent._coerce_output()` attempts to parse the clarify prose as `output_type` JSON and raises `AgentOutputValidationError("Invalid JSON")`, masking the real `metadata.respond_kind` reason.
- **Recommendation:** Inspect `metadata.get("respond_kind")` before JSON coercion and either raise a dedicated `AgentClarificationRequiredError` or surface `respond_kind` prominently in `AgentOutputValidationError`.

## 5. Model Behavior Takeaways (Gemma 4 31B vs Flash Lite vs Gemini 4 Hydrogen)
- **Deterministic Grounding Beats Pure LLM Audits:** Pairing deterministic Python AST/Markdown tools (`scan_repo_ast`, `scan_repo_docs`, `run_drift_crosscheck`) with OpenMinion's `Agent` + `subagent()` + `ActionPolicy` completely eliminates hallucinated file paths, phantom CLI flags, and unauthorized edits.
- **Gemma 4 31B Reasoning Budget & Timeout Guidance:** On OpenAI-compatible endpoints, `gemini/gemma-4-31b-it` consumes thinking tokens before emitting final content (`max_tokens=32` yields empty content; `max_tokens>=512` returns clean JSON in ~8.8–11.2s per call). Multi-step OpenMinion loops with Gemma 4 benefit from `timeout_seconds >= 150` and concise tool schemas.
- **Approval-Gated Write Safety Works Great:** OpenMinion's `min_scope="WRITE_SAFE"` + `approval_callback` makes human-in-the-loop documentation patching ergonomic and auditable — especially when layered with strict workspace-root and `.md`-extension confinement.
