# ReproMinion report — openminion/openminion#1219

## Verdict: **REPRODUCED**

- Reason: all criteria matched: exit_code=1
- Attempts: 1 of 1
- Pinned package: `openminion==0.1.27`
- Last run: exit code `1`, timed out `False`, duration `7.499s`
- Generated: 2026-12-17T12:08:54+00:00 (UTC)

## Issue

- Title: [0.1.26] A text reply holding only the `respond` arguments reaches the user as raw JSON
- URL: https://github.com/openminion/openminion/issues/1219
- State: open | Labels: question, area:providers, status:maintainer-investigation

## Reproduction plan

- Bug summary: Verify that a plain-text reply containing only the arguments of the offered `respond` tool is either recovered as a `respond` call or detected as a raw tool payload, rather than being returned to the user unchanged.
- Hypothesis: _not stated_
- Expected behaviour being asserted: On the buggy build, the final assertion fails with calls=[] and leak_detected=False for the bare `respond` arguments payload.
- Deterministic criteria: `exit_nonzero`
- Model-proposed pin: `openminion==0.1.27`

### Script run (`repro.py`)

````python
from openminion.modules.llm.providers.tool_calling import (
    detect_raw_tool_payload_json,
    extract_fallback_tool_calls_from_text,
)

ALLOWED = {"respond", "tool_request", "clarify"}


def inspect(text):
    calls = extract_fallback_tool_calls_from_text(
        text,
        model_name="gpt-oss-120b",
        allowed_tool_names=ALLOWED,
    )
    return [call.name for call in calls], bool(detect_raw_tool_payload_json(text))


wrapped = '{"tool_calls": [{"name": "respond", "arguments": {"answer": "Here is the plan."}}]}'
wrapped_names, wrapped_leak = inspect(wrapped)
assert wrapped_names == ["respond"], (
    f"wrapped respond payload should extract as respond; got calls={wrapped_names!r}"
)
assert wrapped_leak is True, (
    f"wrapped respond payload should remain detectable; leak_detected={wrapped_leak!r}"
)

negative = '{"answer": "requested JSON", "columns": ["step", "owner"]}'
negative_names, negative_leak = inspect(negative)
assert negative_names == [] and negative_leak is False, (
    "a requested JSON object with extra keys must not be treated as a tool payload; "
    f"got calls={negative_names!r}, leak_detected={negative_leak!r}"
)

neighbour = '{"freshness": {"mode": "local_only"}, "task_update": {"summary": "x"}}'
neighbour_names, neighbour_leak = inspect(neighbour)
assert neighbour_names == [] and neighbour_leak is False, (
    "a respond-shaped object missing required `answer` must not be treated as a tool payload; "
    f"got calls={neighbour_names!r}, leak_detected={neighbour_leak!r}"
)

bare = '{"answer": "Here is the plan.", "freshness": {"mode": "local_only"}}'
bare_names, bare_leak = inspect(bare)
assert set(bare_names) <= {"respond"}, (
    f"bare respond arguments must not be mapped to another tool; got calls={bare_names!r}"
)
assert bare_names == ["respond"] or bare_leak is True, (
    "bare respond arguments leaked: expected either calls=['respond'] or "
    "leak_detected=True, but got "
    f"calls={bare_names!r} and leak_detected={bare_leak!r}"
)
````

## Evidence

| criterion | value | passed | detail |
|---|---|---|---|
| `exit_nonzero` | — | True | exit_code=1 |

- Command: sandbox python on `repro.py` (cwd inside `out/_sandboxes/`)
- Exit code: `1` | timed out: `False` | duration: `7.499s`
- Script SHA-256: `7a886bc5922a4860163364db458e1ab54ff02fee724d396c11bc8fd1194092db`

**stdout**

````text
(empty)
````

**stderr**

````text
Traceback (most recent call last):
  File "/home/ubuntu/hermes-work/reprominion/out/_sandboxes/openminion-openminion-1219/attempt-1/repro.py", line 46, in <module>
    assert bare_names == ["respond"] or bare_leak is True, (
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: bare respond arguments leaked: expected either calls=['respond'] or leak_detected=True, but got calls=[] and leak_detected=False
````

## Determinism check

- Runs: 2
- Identical outcome: True
- Second run exit code: 1 (timed out: False)
- Detail: second run: REPRODUCED — all criteria matched: exit_code=1

## Attempts

| attempt | verdict | exit | duration | notes |
|---|---|---|---|---|
| 1 | REPRODUCED | 1 | 7.499 | all criteria matched: exit_code=1 |

## OpenMinion SDK building blocks used

| block | how it was used here |
|---|---|
| Structured output (Pydantic ReproPlan) + sessions | Planner Agent(output_type=ReproPlan, tools=[]) on issue-scoped session_id=reprominion-openminion-openminion-1219; attempts=1 reuse the same Agent/session. Last plan: llm_calls=None, latency=Nones. |
| Delegation (bounded subagent) + approval_callback | determinism-verifier subagent re-ran the script through run_repro_script (WRITE_SAFE, approval-gated); source=deterministic-fallback, reply=''. |
| Streaming/progress callback + diagnostics | Agent.run_stream(on_delta=...) captured PhaseStatus progress events into run.log; `openminion doctor --check-turn --json` recorded in the demo manifest. |

## Environment

- OpenMinion SDK version: `0.1.27`
- Provider: `openai-compatible` (api.tokenrouter.com)
- Primary model: `deepseek/deepseek-v4.1-flash-1214-free`
- Fallback model configured: `deepseek/deepseek-v4.1-flash-1017-free`
- Sandbox Python: `/home/ubuntu/hermes-work/reprominion/out/_envs/openminion-0.1.27/bin/python`
- Sandbox env cache reused: `True`
- Model prompt/plan latency: `11.99s` total

## Notes

- Plan source: real planner turn (TokenRouter deepseek/deepseek-v4.1-flash-1214-free) returned schema-divergent JSON; ReproMinion recover_plan_from_text() mapped it to ReproPlan. Raw assistant message preserved in demo/1219/model_raw_attempt-1.json (OpenMinion session store turns.rowid=59, turn_id=8cda76e2904c491cba5e5a01340ef2f0). Sandbox + verdict below are from that recovered plan.

## Honest limits

- The sandbox is isolation-lite: a per-version venv, a fresh working directory, a scrubbed environment and a timeout. The static script guard is a best-effort review aid, not a security boundary.
- The verdict is only as good as the model-authored script and its assertions; ReproMinion reports the evidence (stdout/stderr, exit code, criterion table) so a human can check it.
- A REPRODUCED verdict means the issue's expected behaviour was violated on the pinned version in this environment; it does not prove the maintainers' intended fix or the bug's root cause.
- Publishing is approval-gated and dry-run by default; this report never implies a comment was posted.

