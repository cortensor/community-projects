"""Two idempotent, high-fidelity offline demo traces seeded through real analyzers."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any

from minion_xray.analyzer.cache_diff import compute_cache_bust_diff
from minion_xray.analyzer.context import parse_context_segments
from minion_xray.analyzer.rules import analyze_run_findings
from minion_xray.analyzer.tokenizer import estimate_cost_usd
from minion_xray.models import (
    CacheBustDiff,
    DiagnosisReport,
    HealthFinding,
    LLMCallRecord,
    ProtocolKind,
    TraceRunSummary,
)
from minion_xray.storage.db import TraceStore

BLOAT_RUN_ID = "demo-bloat-tax"
CACHE_RUN_ID = "demo-cache-bust"
_DEMO_IDS = (BLOAT_RUN_ID, CACHE_RUN_ID)

_BLOAT_SYSTEM = "You are Minion X-Ray's debugging engineer. Diagnose the failing auth refresh test by inspecting source files and command output. Keep changes minimal."
_BLOAT_USER = "The session refresh test in tests/test_auth.py fails in CI. Find the root cause and propose a fix. Inspect the build log and relevant source first, then verify by running the tests."
_BLOAT_PYTEST_ERROR = "============================= test session starts ==============================\nplatform linux -- Python 3.12.4, pytest-8.3.2\ncollected 6 items\n\ntests/test_auth.py::test_refresh_rotates_session FAILED\nE   AssertionError: expected status 401 for reused refresh token, got 200\nE   assert 200 == 401\ntests/test_auth.py::test_refresh_rejects_expired_token PASSED\n========================= 1 failed, 1 passed in 0.42s ========================="
_REVIEW_USER = "Review PR #482: refresh token rotation and session refresh logic in the auth module. Focus on replay attacks, concurrent refresh, and middleware validation order."
_SYSTEM_TEMPLATE = "You are Minion X-Ray's meticulous senior code reviewer.\nCurrent time: {timestamp}\nReview pull request #482 for correctness, security and test coverage. Cite file paths and line numbers precisely. Answer in English. Be precise and concise in every answer."
_SESSION_CODE = "def refresh_session(token: str) -> Session:\n    claims = decode_token(token)\n    if claims.expired or claims.jti in revoke_list:\n        raise Unauthorized()\n    return issue_session(rotate=True)"
_MIDDLEWARE_CODE = "class AuthMiddleware:\n    async def __call__(self, request, call_next):\n        session = resolve_session(request.cookies)\n        request.state.user = session.user if session else None\n        return await call_next(request)"
_GREP_RESULT = "tests/test_auth.py:41: refresh_session(expired_token)\ntests/test_auth.py:58: refresh_session(reused_token)\ntests/test_auth.py:72: concurrent_refresh(session)"
_ANTHROPIC_TOOLS: list[dict[str, Any]] = json.loads(
    """[
      {"name": "read_file", "description": "Read a repository file", "input_schema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
      {"name": "grep", "description": "Search the repository", "input_schema": {"type": "object", "properties": {"pattern": {"type": "string"}, "path": {"type": "string"}}, "required": ["pattern"]}}
    ]"""
)
_BLOAT_REPORT_TEMPLATE = """{
  "health_score": 34, "executive_summary": "This 7-round bug-fix session was derailed by the ~14k-token build.log read in call 3: the log was resent in full across the next 4 rounds (calls 4-7), costing ~<dead_waste> tokens in dead-weight compound billing. Calls 5-7 then retried pytest with identical arguments without absorbing the failure, trapped in a loop.",
  "root_causes": [
    {"category": "BLOAT_TOOL_OUTPUT", "call_index": 3, "explanation": "read_file(build.log) injected ~14k tokens of repeated compiler errors in a single shot.", "impact_tokens": <bloat_waste>},
    {"category": "DEAD_WEIGHT_CONTEXT", "call_index": 5, "explanation": "The same build.log tool_result recurred in calls 3-7 and is billed on occurrences-1.", "impact_tokens": <dead_waste>},
    {"category": "LOOP_THRASHING", "call_index": 7, "explanation": "Three consecutive rounds retried run_pytest(tests/test_auth.py) with identical arguments and identical error output.", "impact_tokens": 0}
  ],
  "recommendations": [
    {"priority": 1, "title": "Truncate oversized build logs", "concrete_change": "Keep only the first 80 lines and the trailing error summary from build.log; collapse repeated frames in the middle into counts.", "expected_token_saving_pct": 85.0},
    {"priority": 2, "title": "Drop dead-weight tool output from later turns", "concrete_change": "Rewrite the build.log takeaway as a 6-line summary and replace the raw tool_result in the next request.", "expected_token_saving_pct": 70.0},
    {"priority": 3, "title": "Break the pytest retry loop", "concrete_change": "Stop rerunning the same command; compare the failing assertions first and fix the token-reuse check in session.ts.", "expected_token_saving_pct": 20.0}
  ],
  "cache_audit_summary": "The prefix only appended new messages and stayed intact; cache hit rate climbed steadily to ~94% with no cache bust.", "tool_audit_summary": "read_file(build.log) was the only oversized output; run_pytest repeated identical arguments and failure output for 3 rounds."
}"""
_CACHE_REPORT_TEMPLATE = """{
  "health_score": 58, "executive_summary": "Cache hit rate climbed to 91% over the first 3 calls, but call 4 changed the per-second timestamp in the system prompt from 09:42:17 to 09:42:18. The sent prefix diverged at that second in the system section, resetting the hit rate to zero and wasting ~<bust_waste> tokens in cache recomputation.",
  "root_causes": [
    {"category": "CACHE_BUST", "call_index": 4, "explanation": "A dynamic timestamp sits at the front of the cacheable system prompt; a per-second change invalidates the cache for all following tool definitions and messages.", "impact_tokens": <bust_waste>}
  ],
  "recommendations": [
    {"priority": 1, "title": "Move the dynamic timestamp out of the system prompt", "concrete_change": "Inject Current time at the end of the current user message; keep system, tools, and history byte-identical.", "expected_token_saving_pct": 60.0},
    {"priority": 2, "title": "Freeze the cacheable prefix", "concrete_change": "Split the prompt into a static prefix (system + tools) and a dynamic tail, and set explicit cache_control on the static prefix.", "expected_token_saving_pct": 40.0},
    {"priority": 3, "title": "Monitor cache hit rate drops", "concrete_change": "Record cache_hit_ratio per call in the proxy; alert immediately when it falls more than 25% from the previous call and print the LCP divergence snippet.", "expected_token_saving_pct": 15.0}
  ],
  "cache_audit_summary": "A per-second timestamp change in the call 4 system section diverged the prefix, dropping the hit rate from 91% to 0%.", "tool_audit_summary": "Code review used only small read_file/grep results; no oversized output, dead-weight context, or tool loops."
}"""


@lru_cache(maxsize=1)
def _build_build_log() -> str:
    lines = [
        f"[build] src/modules/auth/session.ts:{100 + i}:17 - error TS2345: "
        f"Argument of type 'SessionToken' is not assignable to 'VerifiedClaims'. (frame {i:04d})"
        for i in range(1, 401)
    ]
    lines.append("Build failed with 400 errors. Full trace written to build.log.")
    return "\n".join(lines)


def _chat_pair(tool_id: str, name: str, args: dict[str, Any], result: str) -> list[dict[str, Any]]:
    call = {
        "id": tool_id,
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)},
    }
    return [
        {"role": "assistant", "content": "", "tool_calls": [call]},
        {"role": "tool", "tool_call_id": tool_id, "name": name, "content": result},
    ]


def _bloat_messages(round_index: int) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": _BLOAT_SYSTEM},
        {"role": "user", "content": _BLOAT_USER},
    ]
    test_code = "def test_refresh_rotates_session(client):\n    old = login(client)\n    assert refresh(client, old).status_code == 401"
    events = [
        (2, "call_pkg", "read_file", {"path": "package.json"}, '{"name":"minion-xray"}'),
        (3, "call_log", "read_file", {"path": "build.log"}, _build_build_log()),
        (4, "call_test", "read_file", {"path": "tests/test_auth.py"}, test_code),
    ]
    events += [
        (
            n,
            f"call_pytest_{n}",
            "run_pytest",
            {"test_path": "tests/test_auth.py"},
            _BLOAT_PYTEST_ERROR,
        )
        for n in range(5, 8)
    ]
    for threshold, tool_id, name, args, result in events:
        if round_index >= threshold:
            messages += _chat_pair(tool_id, name, args, result)
    return messages


def _bloat_body(round_index: int) -> dict[str, Any]:
    return {"model": "deepseek-chat", "messages": _bloat_messages(round_index), "temperature": 0}


def _anthropic_pair(
    tool_id: str, name: str, args: dict[str, Any], result: str
) -> list[dict[str, Any]]:
    assistant = {
        "role": "assistant",
        "content": [
            {"type": "text", "text": f"Calling {name} to inspect the relevant implementation."},
            {"type": "tool_use", "id": tool_id, "name": name, "input": args},
        ],
    }
    tool_result = {
        "role": "user",
        "content": [{"type": "tool_result", "tool_use_id": tool_id, "content": result}],
    }
    return [assistant, tool_result]


def _cache_messages(round_index: int) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = [{"role": "user", "content": _REVIEW_USER}]
    if round_index >= 2:
        messages += _anthropic_pair(
            "toolu_read_session", "read_file", {"path": "src/auth/session.ts"}, _SESSION_CODE
        )
    if round_index >= 3:
        messages += [
            {"role": "assistant", "content": "Refresh skips jti-reuse checks, allowing replay."},
            {"role": "user", "content": "Continue checking middleware and test coverage."},
        ]
    if round_index >= 4:
        messages += _anthropic_pair(
            "toolu_read_mw", "read_file", {"path": "src/middleware/auth.ts"}, _MIDDLEWARE_CODE
        )
    if round_index >= 5:
        messages += [
            {"role": "assistant", "content": "Middleware ordering is correct; tests missing."},
            {"role": "user", "content": "Check test coverage for refreshSession."},
        ]
    if round_index >= 6:
        messages += _anthropic_pair(
            "toolu_grep", "grep", {"pattern": "refreshSession", "path": "tests/"}, _GREP_RESULT
        )
    return messages


def _cache_body(round_index: int) -> dict[str, Any]:
    stamp = "2026-12-16 09:42:17" if round_index <= 3 else "2026-12-16 09:42:18"
    return {
        "model": "claude-sonnet-5",
        "max_tokens": 1024,
        "system": _SYSTEM_TEMPLATE.format(timestamp=stamp),
        "tools": _ANTHROPIC_TOOLS,
        "messages": _cache_messages(round_index),
    }


def _insert_demo_call(
    store: TraceStore,
    *,
    run_id: str,
    call_index: int,
    ts: datetime,
    protocol: ProtocolKind,
    body: dict[str, Any],
    cached_tokens: int,
    output_tokens: int,
    total_input_tokens: int,
    cache_diff: CacheBustDiff | None,
) -> LLMCallRecord:
    raw_segments = parse_context_segments(protocol, body)
    input_tokens = total_input_tokens or sum(s.estimated_tokens for s in raw_segments)
    segments = parse_context_segments(protocol, body, total_input_tokens=input_tokens)
    cached = min(input_tokens, max(0, cached_tokens))
    ratio = round(cached / input_tokens, 6) if input_tokens > 0 else 0.0
    labels = list(dict.fromkeys(seg.label for seg in segments if seg.kind == "tool_call"))
    record = LLMCallRecord(
        call_id=f"{run_id}-call-{call_index}",
        run_id=run_id,
        call_index=call_index,
        ts=ts.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        protocol=protocol,
        model=str(body.get("model", "")),
        latency_ms=1500 + call_index * 180,
        ttft_ms=320 + call_index * 20,
        status_code=200,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cached_input_tokens=cached,
        cache_hit_ratio=ratio,
        usage_source="provider",
        estimated_cost_usd=estimate_cost_usd(
            str(body.get("model", "")), input_tokens, output_tokens, cached
        ),
        segments=segments,
        cache_diff=cache_diff,
        tool_calls=labels,
    )
    return store.insert_call(record, json.dumps(body, ensure_ascii=False))


def _report_from_template(
    run_id: str, template: str, findings: list[HealthFinding]
) -> DiagnosisReport:
    waste = {
        code: sum(item.wasted_tokens for item in findings if item.code == code)
        for code in ("BLOAT_TOOL_OUTPUT", "DEAD_WEIGHT_CONTEXT", "CACHE_BUST")
    }
    text = template
    for key, code in (
        ("bloat_waste", "BLOAT_TOOL_OUTPUT"),
        ("dead_waste", "DEAD_WEIGHT_CONTEXT"),
        ("bust_waste", "CACHE_BUST"),
    ):
        text = text.replace(f"<{key}>", str(waste[code]))
    return DiagnosisReport.model_validate({**json.loads(text), "run_id": run_id})


def _persist(store: TraceStore, run_id: str, calls: list[LLMCallRecord], template: str) -> None:
    findings = analyze_run_findings(run_id, calls)
    store.replace_findings(run_id, findings)
    store.save_diagnosis(_report_from_template(run_id, template, findings))
    store.update_run_status(run_id, "completed")


def _seed_calls(
    store: TraceStore,
    *,
    run_id: str,
    title: str,
    session_id: str,
    protocol: ProtocolKind,
    bodies: list[dict[str, Any]],
    inputs: list[int],
    cached_inputs: list[int],
    outputs: list[int],
    base: datetime,
    step_seconds: int,
) -> list[LLMCallRecord]:
    run = store.create_run(title=title, run_id=run_id, session_id=session_id, source="demo")
    calls: list[LLMCallRecord] = []
    for index, body in enumerate(bodies, 1):
        diff: CacheBustDiff | None = None
        if index >= 2:
            prev_ratio = round(cached_inputs[index - 2] / inputs[index - 2], 6)
            curr_ratio = round(cached_inputs[index - 1] / inputs[index - 1], 6)
            diff = compute_cache_bust_diff(
                protocol,
                bodies[index - 2],
                body,
                call_index=index,
                prev_call_index=index - 1,
                prev_cache_hit_ratio=prev_ratio,
                curr_cache_hit_ratio=curr_ratio,
                prev_input_tokens=inputs[index - 2],
            )
        calls.append(
            _insert_demo_call(
                store,
                run_id=run.run_id,
                call_index=index,
                ts=base + timedelta(seconds=index * step_seconds),
                protocol=protocol,
                body=body,
                cached_tokens=cached_inputs[index - 1],
                output_tokens=outputs[index - 1],
                total_input_tokens=inputs[index - 1],
                cache_diff=diff,
            )
        )
    return calls


def _seed_bloat_demo(store: TraceStore) -> None:
    bodies = [_bloat_body(index) for index in range(1, 8)]
    inputs = [
        sum(seg.estimated_tokens for seg in parse_context_segments("openai_chat", body))
        for body in bodies
    ]
    ratios = [0.0, 0.52, 0.81, 0.86, 0.90, 0.92, 0.94]
    cached_inputs = [round(tokens * ratio) for tokens, ratio in zip(inputs, ratios, strict=True)]
    calls = _seed_calls(
        store,
        run_id=BLOAT_RUN_ID,
        title="Demo · Fix auth session refresh (14k log dead-weight tax)",
        session_id="demo-session-bloat",
        protocol="openai_chat",
        bodies=bodies,
        inputs=inputs,
        cached_inputs=cached_inputs,
        outputs=[180, 220, 260, 240, 280, 260, 300],
        base=datetime(2026, 12, 15, 14, 10, 0, tzinfo=UTC),
        step_seconds=24,
    )
    _persist(store, BLOAT_RUN_ID, calls, _BLOAT_REPORT_TEMPLATE)


def _seed_cache_demo(store: TraceStore) -> None:
    calls = _seed_calls(
        store,
        run_id=CACHE_RUN_ID,
        title="Demo · Code review (system timestamp busts prompt cache)",
        session_id="demo-session-cache",
        protocol="anthropic_messages",
        bodies=[_cache_body(index) for index in range(1, 7)],
        inputs=[190, 450, 700, 760, 1020, 1450],
        cached_inputs=[0, 279, 637, 0, 653, 1290],
        outputs=[220, 260, 310, 340, 320, 360],
        base=datetime(2026, 12, 16, 9, 42, 15, tzinfo=UTC),
        step_seconds=19,
    )
    _persist(store, CACHE_RUN_ID, calls, _CACHE_REPORT_TEMPLATE)


def load_demo_traces(store: TraceStore) -> list[TraceRunSummary]:
    """Seed both demo traces idempotently and return their latest summaries."""

    for run_id in _DEMO_IDS:
        if store.run_exists(run_id):
            store.delete_run(run_id)
    _seed_bloat_demo(store)
    _seed_cache_demo(store)
    summaries = {item.run_id: item for item in store.list_runs()}
    return [summaries[run_id] for run_id in _DEMO_IDS if run_id in summaries]
