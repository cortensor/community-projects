# OpenMinion 0.1.26 SDK Feedback, Reproducible Bug Reports & Live Model Comparison

- **Tested SDK:** `openminion==0.1.26` (PyPI) & source checkout `github.com/openminion/openminion` commit `737d479`
- **Test Environment:** Python `3.12.13` (isolated `uv` venv), Windows 11 x64
- **Automated Verification Suite:** `pytest tests/test_sdk_findings.py -v` and `minion-audit probe`

---

## 1. Original Reproducible Bugs Found (with Verified Patches)

Every bug below was reproduced directly on `openminion==0.1.26`, is covered by an automated pytest case in [`tests/test_sdk_findings.py`](tests/test_sdk_findings.py), and includes a verified `git apply --check`-clean patch against `openminion/openminion` `main` (`737d479`) under [`patches/`](patches/).

### BUG-01A & BUG-01B: `Handoff.resolved_description()` crashes with `IndexError` on whitespace-only `target.instructions`, and whitespace overrides yield empty tool metadata

- **Location:** `src/openminion/api/handoff.py:148-159`
- **Reproduction (`pytest tests/test_sdk_findings.py -k bug_01`):**
  ```python
  from openminion import Agent, Handoff

  # BUG-01A: crashes with IndexError: list index out of range
  peer = Agent(name="peer", instructions="   \n  ")
  Handoff(target=peer).resolved_description()

  # BUG-01B: whitespace overrides return empty strings instead of falling back
  Handoff(target=Agent(name="peer", instructions="Real instructions"), description="   ").resolved_description()
  # -> '' (expected 'Real instructions')
  Handoff(target=Agent(name="peer"), name="   ").resolved_name()
  # -> '' (expected 'transfer_to_peer')
  Handoff(target=Agent(name="   ")).resolved_name()
  # -> 'transfer_to_   ' (expected 'transfer_to_agent')
  ```
- **Root Cause:** `if self.name:` and `if self.description:` check truthiness before `.strip()`, and `str(instr).strip().splitlines()[0] if instr else ""` checks truthiness of raw `instr` before stripping, so whitespace-only `instr` produces `[][0]`.
- **Expected Behavior:** Whitespace-only overrides and target fields fall back to clean non-empty defaults (`transfer_to_agent` / `"Delegate this turn to the peer agent."`).
- **Verified Patch:** [`patches/0001-fix-handoff-whitespace-resolution.patch`](patches/0001-fix-handoff-whitespace-resolution.patch) (`git apply --check` exit 0 on `737d479`).

---

### BUG-02: `Agent._coerce_output()` fails when provider prose includes an earlier JSON snippet before the schema-valid JSON answer

- **Location:** `src/openminion/api/agent.py:286-305` and `495-508`
- **Reproduction (`pytest tests/test_sdk_findings.py -k bug_02`):**
  ```python
  from pydantic import BaseModel
  from openminion import Agent

  class Verdict(BaseModel):
      decision: str
      reason: str

  agent = Agent(output_type=Verdict)
  prose = 'Tool metadata: {"status": "ok"}. Final verdict: {"decision": "approve", "reason": "all checks passed"}'
  agent._coerce_output(prose)
  # Raises AgentOutputValidationError validating {'status': 'ok'} against Verdict
  ```
- **Root Cause:** `_extract_json_object()` returns only the **first** decodable `{...}` span in the text. `_coerce_output()` never tries subsequent `{...}` spans even when the schema-valid object appears later in the same reply.
- **Expected Behavior:** Iterate through all top-level decodable JSON object spans (`_iter_json_objects`) and validate each candidate before raising `AgentOutputValidationError`.
- **Verified Patch:** [`patches/0002-fix-agent-json-object-recovery.patch`](patches/0002-fix-agent-json-object-recovery.patch) (`git apply --check` exit 0 on `737d479`).

---

### BUG-03: `CortensorProvider.complete()` raises raw `AssertionError` when `empty_result_max_attempts <= 0` (and `ValueError` on negative backoff)

- **Location:** `src/openminion/modules/llm/providers/cortensor/adapter.py:84-94, 112, 156, 198`
- **Reproduction (`pytest tests/test_sdk_findings.py -k bug_03`):**
  ```python
  from openminion.modules.llm.providers.cortensor.adapter import CortensorProvider
  from openminion.modules.llm.schemas import LLMRequest, Message

  provider = CortensorProvider()
  req = LLMRequest(messages=[Message(role="user", content="ping")], model="gpt-oss-20b")
  provider.complete(req, {"model": "gpt-oss-20b", "empty_result_max_attempts": 0})
  # Raises AssertionError at `assert parsed is not None` instead of executing >= 1 attempt
  ```
- **Root Cause:** `while attempt < empty_result_max_attempts:` is skipped entirely when `empty_result_max_attempts <= 0`, leaving `parsed is None` and `last_error is None`, which falls through directly to `assert parsed is not None`. Similarly, negative `empty_result_backoff_ms` causes `random.randint(0, int(backoff * 0.3))` to raise `ValueError`.
- **Expected Behavior:** Clamp `empty_result_max_attempts` to `>= 1`, `empty_result_backoff_ms` to `>= 0`, and `empty_result_max_backoff_ms >= empty_result_backoff_ms`.
- **Verified Patch:** [`patches/0003-fix-cortensor-empty-attempts-guard.patch`](patches/0003-fix-cortensor-empty-attempts-guard.patch) (`git apply --check` exit 0 on `737d479`).

---

## 2. Live Runtime Observations & Upstream Issues Confirmed

During real model-backed execution on `openminion==0.1.26`, we also verified four high-impact developer-experience issues (cross-referencing existing open issues where applicable):

| ID | Observation | Upstream Ref / Status |
| --- | --- | --- |
| **OBS-01** | Combining `forced_tools=[...]` and raw JSON `output_type=AuditVerdict` in a single turn frequently triggers `[act] closure judgment unavailable` because `_decode_bridge_json_like` recursively decodes JSON strings in `ClosureJudgment.final_answer`. Separating tool gathering (Stage 1) from structured synthesis (`tools=[]`, Stage 2) resolved this cleanly. | Confirmed open issue [`#1087`](https://github.com/openminion/openminion/issues/1087) |
| **OBS-02** | `result.metadata["model"]` reports the literal `"brain-orchestrator"` instead of the actual configured model ID (`google/gemma-4-31b-it` / `openai/gpt-4.1-mini`), reducing audit log traceability. | New observability observation |
| **OBS-03** | `openminion setup --list-providers` lists `cortensor-portal` and `gemini`, but putting those IDs in `agents.<id>.provider` raises `ProviderError: Unknown provider`. `ProviderError` also omits the upstream HTTP error body (`HTTP 404: HTTP 404`), complicating model-name vs. billing triage. | Verified via `minion-audit probe` (`DX-01`) |
| **OBS-04** | `subagent(parent, ...)` drops `parent.agent_id` (`child.agent_id` becomes `None`), and `@tool(min_scope="READ_ONLYY")` / unknown `forced_tools` are accepted silently. `MinionAudit` guards all three via static rules `OM002`, `OM003`, `OM004` and copies `child.agent_id = parent.agent_id`. | Confirmed open issues [`#949`](https://github.com/openminion/openminion/issues/949), [`#1104`](https://github.com/openminion/openminion/issues/1104), [`#1105`](https://github.com/openminion/openminion/issues/1105) |

---

## 3. Real Model-Backed Runs (Including Gemma 4)

All runs executed against `examples/sample_agent_repo` via `minion-audit audit` on `openminion==0.1.26` with zero mocked provider responses:

| Run | Provider / Model | Workflow Stages | Wall Time | `run_state` | Tool Verified | Structured Output (`AuditVerdict`) | Approval Gate (`write_audit_report`) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **Live 1 (Gemma 4)** | `openrouter` / `google/gemma-4-31b-it` | Stage 1 (`forced_tools` + `run_stream`) + Stage 2 (`output_type=AuditVerdict`) | `24.6s` | `completed` (`run_id: 0b9c7bc8...`) | `true` (`1` call, `28` stream events) | **Direct Pydantic pass** (`used_output_recovery=false`) — `BLOCK`, `9` crit/high, 5 accurate remediations | N/A |
| **Live 2 (Full ALLOW)** | `openrouter` / `openai/gpt-4.1-mini` | Stage 1 + Stage 2 + `subagent` verifier + `resume=True` follow-up + `ALLOW` write + `MemoryBundle` | `69.1s` | `completed` (`run_id: 1b087ef1...`) | `true` (`1` call, `23` stream events) | Subagent `VerifierAssessment` passed directly; primary turn hit `#1087`/prose edge & preserved deterministic verdict | **`ALLOW`** (`call_yVLsqJHY...`) — Markdown report persisted |
| **Live 3 (Policy DENY)** | `openrouter` / `openai/gpt-4.1-mini` | Stage 1 + Stage 2 + `DENY` write gate | `46.6s` | `completed` (`run_id: 321d7779...`) | `true` (`1` call, `27` stream events) | Deterministic fallback preserved | **`DENY`** (`call_o533Xzcd...`) — file NOT created |

### Gemma 4 Specific Takeaways (`google/gemma-4-31b-it`)
- **Tool calling:** Reliably invoked `scan_repository_findings` on the first turn (`tool_verified=true`, `28` streaming events) via OpenMinion's `hybrid` strategy.
- **Structured JSON adherence:** Outperformed `openai/gpt-4.1-mini` on Stage 2 (`output_type=AuditVerdict`)—returning clean, schema-valid JSON on the first attempt (`used_output_recovery=false`) with accurate Cortensor Router/Portal remediation advice (`provider='openai'`, `timeout_seconds >= 180`, `empty_result_max_attempts >= 1`).
- **Latency:** Completed the full two-stage tool + structured-verdict pipeline in `24.6s` end-to-end on Windows (including `APIRuntime` bootstrap).

---

## 4. Reproducing All Tests Locally

```bash
# 1. Run full offline unit + OpenMinion SDK integration + bug-reproduction suite
pytest -v

# 2. Run the interactive OpenMinion 0.1.26 building-block probe
minion-audit probe

# 3. Verify all 3 patches apply cleanly against openminion/openminion main (737d479)
git -C <openminion-checkout> apply --check patches/0001-fix-handoff-whitespace-resolution.patch
git -C <openminion-checkout> apply --check patches/0002-fix-agent-json-object-recovery.patch
git -C <openminion-checkout> apply --check patches/0003-fix-cortensor-empty-attempts-guard.patch
```
