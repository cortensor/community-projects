# What We Learned & Actionable Feedback

## 1. Silent Fallback on Invalid `CORTENSOR_*` Env Overrides
- **Observation**: In `openminion/modules/llm/providers/cortensor/config.py`, `_positive_int_override()` returns `default` when `CORTENSOR_SESSION_ID="0"` or `CORTENSOR_MAX_TOKENS="-5"` without logging a warning.
- **Repro**: `python repros/repro_cortensor_env_override.py`
- **Suggestion**: Emit a structured warning via logger or `doctor` check when an explicit env override fails positive-integer validation so operators do not unknowingly fall back to `session_id=1`.

## 2. Splitting Tool-Calling Turns from Pydantic `output_type` Turns
- **Observation**: Combining `@tool` execution and `output_type=BaseModel` in a single `Agent.run()` turn increases the chance of OpenAI-compatible and decentralized router models mixing prose or markdown fences with tool outputs.
- **Repro**: `python repros/repro_tool_vs_output_type.py`
- **Suggestion**: Document the two-turn pattern (`gatherer` with `READ_ONLY` tools -> `synthesizer` with `output_type`) in the official OpenMinion quickstart for router-backed models.

## 3. `Agent(output_type=...)` Validates Client-Side Without Injecting JSON Schema
- **Observation**: In `openminion/api/agent.py`, `Agent._build_payload()` does not serialize `output_type.model_json_schema()` into `override_system_prompt` or `response_format`; only `_coerce_output()` checks the Pydantic model after the LLM responds. On live models (`deepseek-chat`), omitting the explicit schema caused `AgentOutputValidationError` (`10 validation errors`) because the model invented its own JSON keys (`confidence`, nested `findings` objects).
- **Repro**: `python repros/repro_output_type_no_schema.py`
- **Suggestion**: When `output_type` is a Pydantic `BaseModel`, automatically append its compact JSON schema to the system instructions (or pass `response_format` when supported) so `output_type` works reliably out of the box.

## 4. Pre-Flight Tool Schema Budget Awareness for 4K/8K Routers
- **Observation**: When multiple Pydantic-backed tools share nested models (e.g. `TaskCondition`), repeated `$defs` blocks inflate the serialized JSON payload sent to inference routers.
- **Mitigation in this App**: `audit_tool_schema_budget()` scans `$defs` across tool schemas, flags duplicate blocks, and estimates token overhead against 4K and 8K router budgets before sending live turns.
