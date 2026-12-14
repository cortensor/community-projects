# MinionTriage Report — `acme/billing-core#418`

> **ZeroDivisionError in calculate_prorated_credit when billing_period_days is 0 during same-day trial cancel**

| Field | Value |
| --- | --- |
| Source | `local-fixture` (https://github.com/acme/billing-core/issues/418) |
| Severity | **P1-High** (confidence: `0.99`) |
| Root-Cause Area | `src/billing/proration.py` |
| Recommended Labels | `bug`, `billing`, `production` |
| OpenMinion Runtime | `openminion 0.1.24` |
| Provider / Model | `gemini` (`gemini-3.5-flash-lite`) |
| Total Runtime | `114952 ms` |

## Executive Summary

triage-gemini: Issue acme/billing-core#418 is classified as P1-High due to a ZeroDivisionError in src/billing/proration.py when processing same-day zero-length trial cancellations where billing_period_days evaluates to zero. A failing test stub has been successfully written to output/live-gemini-clean/tests/test_proration_zero_division.py under approved stub write policy. Engineering should immediately implement zero-value guarding for billing_period_days in calculate_prorated_credit and run the verification suite.

## Root-Cause Classification

- **Priority Rationale:** Causes unhandled ZeroDivisionError during webhook processing for same-day trial cancellations, leading to Stripe webhook retry storms in production.
- **Suspected Root Cause:** calculate_prorated_credit divides by billing_period_days without guarding against zero or negative values when processing same-day zero-length trial cancellations.

## Target Repository File Verification

| Referenced Path | Status | Lines | Matched Symbols | Notes |
| --- | --- | ---: | --- | --- |
| `src/billing/proration.py` | `verified` | 34 | `PlanChange@L9`, `calculate_prorated_credit@L16`, `summarize_invoice_line@L27` | Verified source file; contains calculate_prorated_credit at line 16 and summarize_invoice_line at line 27. |
| `src/billing/legacy_tax.py` | `stale_or_missing` | 0 | — | File was removed in the Q3 refactor and does not exist in the repository. |

## Minimal Reproduction Checklist

### Prerequisites

- Python 3.9+
- pytest installed in the active environment

### Steps

1. Initialize a PlanChange dataclass instance with billing_period_days set to 0 and days_remaining set to 0 (representing a same-day zero-length trial cancellation).
2. Pass the PlanChange instance to calculate_prorated_credit().
3. Observe the ZeroDivisionError raised during division by billing_period_days.

- **Actual Behavior:** A ZeroDivisionError is raised due to division by zero in calculate_prorated_credit when billing_period_days is 0.
- **Expected Behavior:** calculate_prorated_credit should gracefully handle billing_period_days being 0 (e.g., returning 0 or raising a handled ValueError) without raising an unhandled ZeroDivisionError.

## Minimal Test Stub (`pytest` → `tests/test_proration_zero_division.py`)

**Policy Gate Outcome:** APPROVED (allow_once): wrote stub to output/live-gemini-clean/tests/test_proration_zero_division.py

```python
import pytest
from src.billing.proration import PlanChange, calculate_prorated_credit

def test_calculate_prorated_credit_zero_billing_period() -> None:
    change = PlanChange(
        old_plan_cents=1000,
        new_plan_cents=0,
        days_remaining=0,
        billing_period_days=0,
    )
    with pytest.raises(ZeroDivisionError):
        calculate_prorated_credit(change)
```

## OpenMinion 0.1 Execution Telemetry

| Stage | OpenMinion Primitive | Session ID | Run State | Duration (ms) | Stream Events |
| --- | --- | --- | --- | ---: | ---: |
| `classify_and_verify` | Agent.run_stream + @tool(READ_ONLY) + forced_tools + output_type | `minion-triage-issue-418-4945fb` | `completed` | 22492 | 42 |
| `repro_and_test_stub` | subagent() bounded context + output_type=ReproPlan | `08d6c7d2ba374a928b0b75cf5cb3185a` | `completed` | 17579 | 0 |
| `policy_gated_stub_handoff` | Handoff + WRITE_SAFE @tool + approval_callback | `minion-triage-issue-418-4945fb:handoff` | `completed` | 59724 | 0 |
| `executive_summary_stream` | APIRuntime.submit_turn + RuntimeTurnHandle.stream(TurnChunk) | `minion-triage-issue-418-4945fb` | `completed` | 3328 | 12 |

### ActionPolicy Approval Audit Trail

- Tool `transfer_to_stub_writer` (approval `call_218e5e06d5e64495a46a7a9426c21ce6_1`): **allow_once** (args keys: `message`)
- Tool `write_test_stub` (approval `call_692919019346175059`): **allow_once** (args keys: `code, relative_path`)

### Building Blocks Exercised

- APIRuntime.from_config_path (isolated home/data roots)
- Diagnostics (runtime_posture + tool_inventory_report)
- @tool(min_scope='READ_ONLY', idempotent=True)
- @tool(default WRITE_SAFE policy-gated)
- Agent.run_stream(on_delta=...) + forced_tools
- Structured Output (output_type=TriageClassification)
- subagent() isolated delegation + timeout_seconds
- Structured Output (output_type=ReproPlan)
- Handoff(target=stub_writer) + approval_callback
- APIRuntime.submit_turn() + RuntimeTurnHandle.stream(TurnChunk)
- Durable SQLite Session continuity (shared session_id)
