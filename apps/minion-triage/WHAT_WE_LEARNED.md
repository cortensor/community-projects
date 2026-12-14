# What We Learned — Actionable OpenMinion `0.1.24` Product Feedback

1. **Local-first inspectability is OpenMinion 0.1's strongest differentiator.**
   Bootstrapping a self-contained SQLite runtime (`home_root`/`data_root`), inspecting `runtime_posture()`, enforcing `READ_ONLY` vs. `WRITE_SAFE` risk classes via `ActionPolicy`, and streaming typed `TurnChunk` events through `APIRuntime` made building a deterministic, auditable engineering workflow straightforward without black-box magic.

2. **`subagent()` should inherit `parent.agent_id` (tracked in [`openminion/openminion#949`](https://github.com/openminion/openminion/issues/949) / [`PR #972`](https://github.com/openminion/openminion/pull/972)).**
   - *Observed:* `subagent(parent, ...)` in `src/openminion/api/handoff.py:250-321` omits `agent_id` when constructing the child `Agent`. Any app running on a non-default profile (e.g. `triage-gemini`, `triage-cortensor-portal`, or `examples/sdk/delegation.py --agent reviewer`) silently falls back to the default profile inside child subagents.
   - *Actionable fix:* Pass `agent_id=parent.agent_id` directly inside `subagent()` (the owner accepts an existing `Agent`, whose `agent_id` field is always present; no `getattr(..., None)` fallback needed). Filed upstream as [`openminion/openminion` Issue `#949`](https://github.com/openminion/openminion/issues/949) and addressed in [`PR #972`](https://github.com/openminion/openminion/pull/972) (`Refs #949`).

3. **Live `BrainRunner` `terminal_parent` finalizer summarizes in prose unless the JSON schema contract is injected into the user turn prompt (plus multi-object JSON scanning).**
   - *Observed:* `Agent._build_payload()` (`src/openminion/api/agent.py:158-194`) does not inject `output_type` or `output_type.model_json_schema()` into the runtime turn payload—validation happens post-turn in `Agent._coerce_output()` (`src/openminion/api/agent.py:253-278`). During live `--provider gemini` (`gemini-3.5-flash-lite`) runs, `BrainRunner`'s `terminal_parent` synthesis pass summarized tool results in plain English prose (`- Severity: ...`) whenever the JSON schema was placed only in `instructions` (`override_system_prompt`), failing with `AgentOutputValidationError: Invalid JSON: expected ident at line 1 column 3`. Additionally, `_extract_json_object(text)` stops at the *first* `{...}` span—triggering avoidable `AgentOutputValidationError`s when prose quotes an inline dict before the final JSON block.
   - *Exact reproduction steps:*
     1. Construct `Agent(tools=[...], forced_tools=["verify_file_reference"], output_type=TriageClassification)` with the JSON schema only in `instructions` and plain issue prose in the user `message`.
     2. Call `agent.run_stream(...)` against a live model (`--provider gemini`, `gemini-3.5-flash-lite`).
     3. Inspect `telemetry.db` / `sessions.db` after `AgentOutputValidationError`: the `terminal_parent` outbound message is bulleted prose rather than JSON.
     4. Injecting the explicit RFC 8259 JSON schema contract directly into the user `message` (`_classification_prompt()` and `_repro_prompt()` in `src/minion_triage/workflow.py`) makes live Gemini emit valid structured JSON reliably.
   - *Actionable fix:* Propagate `output_type.model_json_schema()` into `BrainRunner` finalization AND iterate over top-level decodable JSON object spans (`_iter_json_objects(text)`) to return the schema-valid match.

4. **Tool argument validation should preserve explicit `None` values.**
   - *Observed:* `execute_tool_spec_call()` dumps validated Pydantic args with `parsed.model_dump(exclude_none=True)`, which silently replaces an explicit `None` argument with a non-`None` Python default (e.g. `max_results: int | None = 10`).
   - *Actionable fix:* Preserve keys present in `parsed.model_fields_set`.

5. **Peer `Handoff` should propagate active turn controls (`cancel_event`, `timeout_seconds`, `approval_callback`).**
   - *Observed:* `build_delegate_tool()` calls `handoff.target.run(message)` with no kwargs, so parent deadlines, cancellation events, and `approval_callback` hooks stop at the handoff boundary.
   - *Actionable fix:* Propagate active turn controls via a `ContextVar` so `Handoff` matches `API_COMPATIBILITY.md`'s nested-cancellation contract.

6. **Default `default_channel` to `"console"` in `AgentProfileConfig` / `GatewayService`.**
   - *Observed:* Hand-writing a minimal `agents.json` profile without `"default_channel": "console"` fails at `GatewayService` with `inbound authenticity denied (reason=invalid_channel, mode=warn)`.
   - *Actionable fix:* Default blank `default_channel` to `"console"` (or document it in `README.md`'s minimal snippet).

> Full minimal reproductions, exact file/line citations, and ready-to-apply unified patch diffs are in [`UPSTREAM-SDK-FINDINGS.md`](UPSTREAM-SDK-FINDINGS.md) and verified by [`tests/test_upstream_sdk_findings.py`](tests/test_upstream_sdk_findings.py).
