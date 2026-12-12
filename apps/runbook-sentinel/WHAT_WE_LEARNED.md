# What We Learned Building on OpenMinion `0.1.26`

Concrete engineering findings directly observed from building, debugging, and reading the source of `openminion==0.1.26` (`main` `737d4797`):

1. **Optional container parameters on `@tool` functions break stringified-JSON repair (unreported SDK bug found + patched)**
   - Small and OpenAI-compatible models frequently emit `"args": "[\"...\", \"...\"]"` or `"{...}"` as a JSON string for array/object parameters.
   - `openminion/modules/tool/runtime/argument_repair.py` checks `resolved.get("type") in {"array", "object"}` in `_structured_schema_field()`, which works for `list[str]` and `dict[str, str]`, but fails for Pydantic v2 `list[str] | None`, `dict[str, str] | None`, and `BaseModel | None` because Pydantic emits `{"anyOf": [..., {"type": "null"}]}` with no top-level `"type"`.
   - We also observed that `_model_type_coercions()` misses aliased container fields (`Field(alias=...)`) after `repair_field_alias` normalizes keys, and `_decode_json_container()` raises uncaught `json.JSONDecodeError` on malformed `{`/`[` strings instead of yielding a clean `ValidationError`.
   - Full reproduction, upstream test run, and patch live in `../../BUG_REPORT.md` and `../../sdk_bugfix_patch.diff`.

2. **Built-in Brain output redactor replaces tool return dict keys named `secret_*` or `credential_*` with `"[REDACTED]"`**
   - When our read-only tools initially returned `"secret_warnings": [...]` and `"credential_present": False`, OpenMinion's Brain trajectory redactor replaced those values in `outputs.data` with the literal string `"[REDACTED]"` **before** the final synthesis LLM call (`REQ 13`), breaking downstream type expectations (`list` became `str`) and hiding safe boolean readiness flags from the LLM.
   - Workaround: Never expose secrets in tool returns, AND name safe structural fields descriptively without triggering redactor substrings (`exposure_alerts`, `auth_env_name`, `auth_env_configured`), while defensively checking `isinstance(..., list)` in fallback builders.
   - **SDK feedback:** Redacting a `bool` or safe alert metadata object to the string `"[REDACTED]"` silently mutates structured tool schemas; redacting only string values matching secret patterns (or preserving schema types) would avoid confusing downstream LLM reasoning.

3. **`agents.default.name` vs profile dictionary key causes `UnknownProfileError` (aligns with open PR `#923`)**
   - `resolve_agent_identity()` in `base/config/core.py` sets `public_agent_id = requested_agent_id or profile.name`. When `agents.default` specifies `"name": "RunbookSentinel"` and `Agent(...)` omits `agent_id`, gateway routing looks up `"RunbookSentinel"` in `config.agents` and fails with `UnknownProfileError: Valid profiles: 'default'`.
   - Keeping `"name"` unset (so `profile.name == "default"`) and passing `agent_id="default"` on `Agent(...)` resolves cleanly and also avoids `subagent()` dropping `parent.agent_id` (`#949`).

4. **One `Agent.run()` turn triggers many internal Brain LLM calls (`14` HTTP requests for 4 tool calls)**
   - Observing our `LocalWireMockServer` wire capture showed a two-stage pattern per tool turn: intermediate Brain loop tool calls (`{"status": "success", "summary": ...}`) -> forced `submit_output` calls (`ClosureJudgment`, `FinalizationStatus`) -> final user-facing synthesis (`{"outputs": {"data": ...}}`).
   - Implication for Cortensor builders: Because `provider_name == "cortensor"` and `cortensor_portal` disable automatic retries (`max_retries = 0`, `CORTENSOR_PORTAL_RETRY_DISABLED_REASON = "cortensor_portal_no_idempotency"`) and a single agent turn makes ~10+ sequential HTTP requests, setting `timeout_seconds >= 420` (and keeping `Agent(tools=...)` lean) is essential for real decentralized Cortensor nodes. Note also `RunbookSentinel`'s `probe_openminion_config` explicitly checks and flags timeouts below `420s`.

5. **`Agent(output_type=Model)` validates client-side only (`#853`) and console speaker prefixing (`#567`)**
   - `Agent._build_payload()` does not forward `output_type`'s JSON schema to the LLM; schema enforcement happens only in `_coerce_output()` after the reply arrives.
   - On `default_channel="console"`, replies may carry `"<agent>: "` prefixes before JSON. We handled both via explicit schema instructions in prompts, `strip_agent_speaker_prefix()`, balanced-object scanning (`extract_report_from_text()`), single-turn correction, and deterministic `EvidenceLedger` fallback.

6. **`agents.<id>.model` is silently ignored (`#1075`) & import ordering hazard (`#733`)**
   - Setting `"model"` directly on `agents.<id>` does nothing unless placed under `providers.<id>.model` or `provider_config_overrides.model`. `probe_openminion_config` flags this common mistake automatically.
   - During standalone bug-reproduction scripting, importing `openminion.modules.tool.executor` before `openminion.modules.tool.registry` triggers a circular `ImportError`; importing `registry` first avoids it.
