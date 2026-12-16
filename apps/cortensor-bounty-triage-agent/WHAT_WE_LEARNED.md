# What We Learned — Actionable OpenMinion 0.1.27 Feedback

## Single-report validation

[Upstream report #1218](https://github.com/openminion/openminion/issues/1218) covers the single-report contract in OpenMinion 0.1.27. Run `python repro_output_shape.py` alongside `agent.py`. This experiment uses a fixed runtime reply and the real public `Agent.run` and `Agent.run_stream` methods with our Pydantic `TriageReport`. It isolates SDK parsing from provider variability. No model service or credentials are needed.

| Reply | SDK result for both methods | Application result |
|---|---|---|
| One report for 541 | GO for 541 | GO for 541 |
| Array containing only 541 | GO for 541 | Reject |
| Array containing 274 then 541 | SKIP for 274 | Reject |
| Array containing 541 then 274 | GO for 541 | Reject |
| Array containing 274 then an empty object | SKIP for 274 | Reject |
| Empty array | Reject | Reject |

The SDK selected a nested object in eight of the twelve controlled calls. This counts chosen fixtures, not the frequency of errors from live providers. Pydantic itself rejects every array for the single-report schema. The SDK recovery step looks for an object after validation fails, even when the entire reply is already a JSON array.

The application uses `APIRuntime.run_turn` directly. Its earlier parser rejected JSON array strings but treated Python lists as message histories. Only an explicit `messages` history ending in an assistant message now takes that route. A report must also match the requested issue and repository. This is an application-side change. The upstream report is awaiting maintainer review.

## Earlier configuration findings

We reproduced two previously reported configuration problems on Windows with Python 3.12.10 and OpenMinion 0.1.27. Earlier reports cover [the migration hint (#1066)](https://github.com/openminion/openminion/issues/1066) and [unsupported model keys (#1075)](https://github.com/openminion/openminion/issues/1075). This project contributes an offline comparison, a local diagnostic patch and a runtime integration example. No original discovery or upstream acceptance is claimed.

---

## Finding #1 (Bug): Contradictory Legacy Config Error Message
- **File**: `openminion/base/config/parser/payload.py` (lines 60–66 vs. lines 86–90)
- **Local check** — Run `python repro_sdk_finding.py` and inspect Case 3.
- **Steps to reproduce**:
  1. Pass a legacy `"provider": {...}` block to `OpenMinionConfig.from_dict(...)`.
  2. Line 86 raises:
     `ConfigError: Legacy config shape 'provider' is no longer supported. Use 'agent.provider' and 'providers.<name>' instead.`
  3. Follow that exact error message and add `"agent": {"provider": "openai"}`.
  4. Line 60 immediately rejects it:
     `ConfigError: Legacy 'agent' top-level block is no longer supported. Move fields to 'runtime.*' (system-wide) or 'agents.<id>.*' (per-agent).`
- **Impact**: New SDK users hit a contradictory dead-end loop during initial setup.
- **Proposed Fix**: Update line 89 in `payload.py` to direct users to `agents.<id>.provider` and `providers.<name>`. See ready-to-apply patch: `patches/0001-fix-legacy-provider-error-message.patch`.

---

## Finding #2 (Bug): Silent Model Override Drop under `agents.<id>`
- **Reproducible script**: Run `python repro_sdk_finding.py`
- **Expected**: Setting `"model": "my-custom-model"` under `agents.default` overrides the active model (or raises a validation error).
- **Observed**: `OpenMinionConfig.from_dict(...)` silently ignores `agents.default.model` and falls back to `providers.openai.model = "gpt-4.1-mini"`.
- **Workaround**: Use `providers.openai.model` for shared configuration. Case 2 also verifies that the parser retains `agents.default.provider_config_overrides.model` for an individual agent. This check covers parsing only.
- **Recommended Improvement**: Emit a `ConfigValidationError` (or warning) when unknown keys such as `model` appear under `agents.<id>`.

---

## Finding #3 (SDK Ergonomics / Onboarding Gap): `APIRuntime` Python Surface
- **Observed**:
  - `APIRuntime.from_config(...)` requires keyword-only arguments (`config=`, `home_root=`, `data_root=`), does not support `async with`, and exposes `run_turn(payload=...)` rather than `run(...)`.
  - Minimal Python SDK quickstart snippets are absent from the PyPI wheel metadata.
- **Recommended Improvement**: Include a 15-line Python SDK quickstart in the PyPI README and optionally implement `__aenter__` / `__aexit__` on `APIRuntime` so `async with APIRuntime.from_config(...)` works idiomatically.
