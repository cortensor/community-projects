"""Comprehensive offline tests for WP-1 storage, analyzer and demo traces."""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

import pytest

from minion_xray.analyzer import (
    BLOAT_RUN_ID,
    CACHE_RUN_ID,
    analyze_run_findings,
    canonicalize_request_sections,
    compute_cache_bust_diff,
    estimate_cost_usd,
    estimate_tokens,
    load_demo_traces,
    parse_context_segments,
)
from minion_xray.models import (
    CacheBustDiff,
    ContextSegment,
    DiagnosisReport,
    HealthFinding,
    LLMCallRecord,
)
from minion_xray.storage import TraceStore

NOW = "2026-12-16T10:00:00.000Z"


def _seg(
    kind: str,
    label: str,
    tokens: int = 100,
    share: float = 0.1,
    digest: str = "hash00000001",
) -> ContextSegment:
    return ContextSegment(
        kind=kind,
        label=label,
        chars=tokens * 4,
        estimated_tokens=tokens,
        share_ratio=share,
        content_hash=digest,
        preview="preview",
    )


def _call(
    run_id: str,
    index: int,
    *,
    segments: list[ContextSegment] | None = None,
    cache_diff: CacheBustDiff | None = None,
    input_tokens: int = 1000,
    cached_tokens: int = 0,
) -> LLMCallRecord:
    return LLMCallRecord(
        call_id=f"{run_id}-{index}",
        run_id=run_id,
        call_index=index,
        ts=NOW,
        protocol="openai_chat",
        model="deepseek-chat",
        latency_ms=1200,
        ttft_ms=300,
        status_code=200,
        input_tokens=input_tokens,
        output_tokens=200,
        cached_input_tokens=cached_tokens,
        cache_hit_ratio=round(cached_tokens / input_tokens, 6) if input_tokens else 0.0,
        usage_source="provider",
        estimated_cost_usd=estimate_cost_usd("deepseek-chat", input_tokens, 200, cached_tokens),
        segments=segments or [],
        cache_diff=cache_diff,
        tool_calls=[],
    )


def _diff(
    prev_ratio: float, curr_ratio: float, wasted: int = 300, section: str = "system"
) -> CacheBustDiff:
    return CacheBustDiff(
        call_index=2,
        prev_call_index=1,
        prev_cache_hit_ratio=prev_ratio,
        curr_cache_hit_ratio=curr_ratio,
        lcp_char_offset=42,
        divergence_section=section,
        prev_snippet="prev snippet",
        curr_snippet="curr snippet",
        estimated_wasted_tokens=wasted,
    )


def _report(run_id: str) -> DiagnosisReport:
    return DiagnosisReport.model_validate(
        {
            "run_id": run_id,
            "health_score": 72,
            "executive_summary": "summary",
            "root_causes": [
                {
                    "category": "BLOAT_TOOL_OUTPUT",
                    "call_index": 1,
                    "explanation": "explanation",
                    "impact_tokens": 120,
                }
            ],
            "recommendations": [
                {
                    "priority": 1,
                    "title": "trim",
                    "concrete_change": "trim the tool output",
                    "expected_token_saving_pct": 40.0,
                }
            ],
        }
    )


def test_trace_store_schema_wal_and_roundtrip(tmp_db_path: Path) -> None:
    with TraceStore(tmp_db_path) as store:
        run = store.create_run("Roundtrip", run_id="run-1", session_id="sess-1", source="demo")
        assert (run.run_id, run.session_id) == ("run-1", "sess-1")
        assert store.run_exists("run-1") and store.get_next_call_index("run-1") == 1
        call = _call("run-1", 1, segments=[_seg("tool_result", "read_file(a.py)")])
        assert store.insert_call(call, json.dumps({"messages": [{"role": "user"}]})) == call
        assert store.get_next_call_index("run-1") == 2
        last = store.get_last_call_raw("run-1")
        assert last is not None and last[0].model_dump() == call.model_dump()
        assert last[1] == {"messages": [{"role": "user"}]}
        finding = HealthFinding(
            finding_id="finding_1",
            run_id="run-1",
            code="BLOAT_TOOL_OUTPUT",
            severity="warn",
            call_index=1,
            title="t",
            summary="s",
            wasted_tokens=100,
            evidence={"label": "read_file(a.py)"},
        )
        assert store.replace_findings("run-1", [finding]) == [finding]
        assert store.save_diagnosis(_report("run-1")).health_score == 72
        store.set_diagnosis_status("run-1", "running")
        detail = store.get_run_detail("run-1")
        assert detail is not None and detail.diagnosis_status == "running"
        store.save_diagnosis(_report("run-1"))
        detail = store.get_run_detail("run-1")
        assert detail is not None and detail.calls == [call] and detail.findings == [finding]
        assert detail.latest_diagnosis is not None
        assert detail.latest_diagnosis.health_score == 72 and detail.health_score == 72
        assert detail.diagnosis_status == "completed" and detail.finding_count == 1
        assert detail.call_count == 1 and detail.input_tokens == 1000
        assert detail.output_tokens == 200
        store.update_run_status("run-1", "completed")
        assert store.list_runs()[0].status == "completed"
        with sqlite3.connect(tmp_db_path) as conn:
            assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
            tables = {
                r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            assert {"runs", "llm_calls", "findings", "diagnoses"} <= tables
        with pytest.raises(KeyError):
            store.insert_call(_call("missing", 1))
    with pytest.raises(RuntimeError):
        store.list_runs()


def test_trace_store_multithreaded_insert_and_cascade_delete(tmp_db_path: Path) -> None:
    with TraceStore(tmp_db_path) as store:
        store.create_run("Concurrent", run_id="run-mt")
        errors: list[BaseException] = []
        barrier = threading.Barrier(4)

        def worker(offset: int) -> None:
            try:
                barrier.wait()
                for i in range(5):
                    index = offset * 5 + i + 1
                    store.insert_call(_call("run-mt", index, input_tokens=100))
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(n,)) for n in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert errors == []
        calls = store.get_calls_for_run("run-mt")
        assert [call.call_index for call in calls] == list(range(1, 21))
        summary = store.list_runs()[0]
        assert summary.call_count == 20 and summary.input_tokens == 2000
        store.replace_findings("run-mt", [])
        store.save_diagnosis(_report("run-mt"))
        assert store.delete_run("run-mt") is True and store.delete_run("run-mt") is False
        assert store.get_run_detail("run-mt") is None
        with sqlite3.connect(tmp_db_path) as conn:
            for table in ("llm_calls", "findings", "diagnoses"):
                query = f"SELECT COUNT(*) FROM {table} WHERE run_id = 'run-mt'"
                assert conn.execute(query).fetchone()[0] == 0


def test_tokenizer_estimates_and_pricing() -> None:
    assert estimate_tokens("") == 0 and estimate_tokens("a") == 1
    assert estimate_tokens("hello world") == 3 and estimate_tokens("你好世界") == 4
    assert estimate_tokens("abc你好") == 3
    assert estimate_cost_usd("deepseek-chat", 1_000_000, 1_000_000, 500_000) == pytest.approx(
        1.27, abs=1e-6
    )
    assert estimate_cost_usd("unknown-model", 1_000_000, 0) == 0.5
    assert estimate_cost_usd("unknown-model", 0, 0) == 0.0


_CHAT_BODY = {
    "messages": [
        {"role": "system", "content": "You are helpful."},
        {"role": "user", "content": "token sk-supersecret123 and Bearer abc.def.ghi"},
        {
            "role": "assistant",
            "content": "reading",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {
                        "name": "read_file",
                        "arguments": json.dumps({"path": "build.log"}),
                    },
                }
            ],
        },
        {"role": "tool", "tool_call_id": "call_1", "name": "read_file", "content": "ok"},
    ],
    "tools": [{"type": "function", "function": {"name": "read_file"}}],
}
_RESP_BODY = {
    "instructions": "Follow the protocol.",
    "tools": [{"type": "function", "name": "read_file"}],
    "input": [
        {"role": "user", "content": "inspect"},
        {"type": "reasoning", "summary": [{"type": "summary_text", "text": "thinking"}]},
        {
            "type": "function_call",
            "call_id": "fc_1",
            "name": "read_file",
            "arguments": json.dumps({"path": "src/app.py"}),
        },
        {"type": "function_call_output", "call_id": "fc_1", "output": "print('hi')"},
    ],
}
_ANTH_BODY = {
    "system": "You review code.",
    "tools": [{"name": "read_file", "input_schema": {"type": "object"}}],
    "messages": [
        {
            "role": "assistant",
            "content": [
                {"type": "thinking", "thinking": "need file"},
                {"type": "text", "text": "let me check"},
                {
                    "type": "tool_use",
                    "id": "toolu_1",
                    "name": "read_file",
                    "input": {"path": "src/auth.py"},
                },
            ],
        },
        {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": "toolu_1",
                    "content": [{"type": "text", "text": "def auth(): pass"}],
                }
            ],
        },
    ],
}


@pytest.mark.parametrize(
    ("protocol", "body", "kinds", "labels", "total"),
    [
        (
            "openai_chat",
            _CHAT_BODY,
            ["system", "tools", "user", "assistant", "tool_call", "tool_result"],
            ["read_file(build.log)"],
            1000,
        ),
        (
            "openai_responses",
            _RESP_BODY,
            ["system", "tools", "user", "thinking", "tool_call", "tool_result"],
            ["read_file(src/app.py)"],
            800,
        ),
        (
            "anthropic_messages",
            _ANTH_BODY,
            ["system", "tools", "thinking", "assistant", "tool_call", "tool_result"],
            ["read_file(src/auth.py)"],
            900,
        ),
    ],
)
def test_context_segments_all_protocols(
    protocol: str,
    body: dict[str, object],
    kinds: list[str],
    labels: list[str],
    total: int,
) -> None:
    segments = parse_context_segments(protocol, body, total_input_tokens=total)  # type: ignore[arg-type]
    assert [segment.kind for segment in segments] == kinds
    assert all(len(segment.content_hash) == 12 for segment in segments)
    for label in labels:
        assert sum(segment.label == label for segment in segments) == 2
    if protocol == "openai_chat":
        preview = segments[2].preview
        assert "supersecret123" not in preview and "abc.def.ghi" not in preview
    assert sum(segment.estimated_tokens for segment in segments) == total
    assert sum(segment.share_ratio for segment in segments) == pytest.approx(1.0, abs=1e-9)
    assert parse_context_segments("unknown", {}) == []  # type: ignore[arg-type]


def _body(ts: str, extra: str | None = None) -> dict[str, object]:
    messages = [{"role": "user", "content": "检查这份代码"}]
    if extra:
        messages.append({"role": "user", "content": extra})
    return {
        "system": f"当前时间：{ts}\n你是代码审查员。",
        "tools": [
            {"name": "read_file", "input_schema": {"type": "object"}},
            {"name": "grep", "input_schema": {"type": "object"}},
        ],
        "messages": messages,
    }


def _cache_diff(
    prev: dict[str, object],
    curr: dict[str, object],
    protocol: str = "anthropic_messages",
    prev_ratio: float = 0.9,
    curr_ratio: float = 0.9,
    prev_tokens: int = 500,
) -> CacheBustDiff | None:
    return compute_cache_bust_diff(
        protocol,  # type: ignore[arg-type]
        prev,
        curr,
        call_index=2,
        prev_call_index=1,
        prev_cache_hit_ratio=prev_ratio,
        curr_cache_hit_ratio=curr_ratio,
        prev_input_tokens=prev_tokens,
    )


def test_cache_diff_exact_prefix_and_append_no_false_positive() -> None:
    prev = _body("2026-12-16 09:42:17")
    same = _body("2026-12-16 09:42:17")
    appended = _body("2026-12-16 09:42:17", "继续")
    assert _cache_diff(prev, same) is None
    assert _cache_diff(prev, appended) is None


def test_cache_diff_system_timestamp_change() -> None:
    prev = _body("2026-12-16 09:42:17")
    curr = _body("2026-12-16 09:42:18")
    diff = _cache_diff(prev, curr, prev_ratio=0.91, curr_ratio=0.0, prev_tokens=700)
    assert diff is not None and diff.divergence_section == "system"
    assert diff.lcp_char_offset == len("当前时间：2026-12-16 09:42:1")
    assert "09:42:17" in diff.prev_snippet and "09:42:18" in diff.curr_snippet
    assert len(diff.prev_snippet) <= 240 and len(diff.curr_snippet) <= 240
    assert diff.estimated_wasted_tokens > 0


def test_cache_diff_tools_reordered() -> None:
    tool_a = {"type": "function", "function": {"name": "read_file", "description": "A"}}
    tool_b = {"type": "function", "function": {"name": "grep", "description": "B"}}
    messages = [{"role": "user", "content": "find bug"}]
    prev = {"messages": messages, "tools": [tool_a, tool_b]}
    curr = {"messages": messages, "tools": [tool_b, tool_a]}
    labels = [label for label, _ in canonicalize_request_sections("openai_chat", prev)]
    assert labels == ["tools[0]", "tools[1]", "messages[0]"]
    diff = _cache_diff(prev, curr, "openai_chat", 0.8, 0.3)
    assert diff is not None and diff.divergence_section.startswith("tools[")


def test_cache_diff_chinese_utf8_multibyte() -> None:
    prev = {"system": "规则：保持文件不变。", "messages": [{"role": "user", "content": "开始"}]}
    curr = {"system": "规则：保持文件改动。", "messages": [{"role": "user", "content": "开始"}]}
    diff = _cache_diff(prev, curr, "openai_chat", 0.9, 0.2)
    assert diff is not None and diff.divergence_section == "system"
    assert diff.lcp_char_offset == len("规则：保持文件")
    assert "不变" in diff.prev_snippet and "改动" in diff.curr_snippet


def test_rule_bloat_positive_and_negative() -> None:
    segments = [
        _seg("tool_result", "read_file(build.log)", 4000, 0.8, "big000000001"),
        _seg("tool_result", "read_file(a.py)", 500, 0.1, "small0000001"),
        _seg("tool_result", "grep(logs)", 200, 0.4, "share0000001"),
    ]
    findings = analyze_run_findings("r-bloat", [_call("r-bloat", 1, segments=segments)])
    bloat = [item for item in findings if item.code == "BLOAT_TOOL_OUTPUT"]
    assert [item.wasted_tokens for item in bloat] == [4000, 200]
    assert bloat[0].call_index == 1 and bloat[0].evidence["label"] == "read_file(build.log)"


def test_rule_cache_bust_positive_and_negative() -> None:
    calls = [
        _call("r-cache", 1),
        _call("r-cache", 2, cache_diff=_diff(0.8, 0.4, 321)),
        _call("r-cache", 3, cache_diff=_diff(0.9, 0.8, 100)),
        _call("r-cache", 4, cache_diff=_diff(0.3, 0.0, 222)),
    ]
    busts = [item for item in analyze_run_findings("r-cache", calls) if item.code == "CACHE_BUST"]
    assert [item.call_index for item in busts] == [2, 4]
    assert [item.wasted_tokens for item in busts] == [321, 222]
    assert busts[1].severity == "critical"


def test_rule_loop_thrashing_positive_and_negative() -> None:
    def tool_call(name: str, path: str, digest: str) -> ContextSegment:
        return _seg("tool_call", f"{name}({path})", 50, 0.1, digest)

    positive = [
        _call("r-loop", index, segments=[tool_call("run_pytest", "tests/test_auth.py", "s" * 11)])
        for index in range(1, 4)
    ]
    loops = [
        item for item in analyze_run_findings("r-loop", positive) if item.code == "LOOP_THRASHING"
    ]
    assert len(loops) == 1 and loops[0].evidence["occurrences"] == 3
    assert loops[0].evidence["call_indices"] == [1, 2, 3]
    specs = [
        ("read_file", "a.py", "a" * 11),
        ("read_file", "b.py", "b" * 11),
        ("read_file", "c.py", "c" * 11),
        ("run_pytest", "tests/test_x.py", "d" * 11),
        ("run_pytest", "tests/test_x.py", "d" * 11),
    ]
    negative = [
        _call("r-loop-neg", index, segments=[tool_call(name, path, digest)])
        for index, (name, path, digest) in enumerate(specs, 1)
    ]
    assert analyze_run_findings("r-loop-neg", negative) == []


def test_rule_dead_weight_positive_exact_tax_and_negative() -> None:
    def result(digest: str, tokens: int) -> ContextSegment:
        return _seg("tool_result", "read_file(build.log)", tokens, 0.2, digest)

    positive = [
        _call("r-dead", index, segments=[result("dead00000001", 2000)]) for index in range(1, 5)
    ]
    dead = [
        item
        for item in analyze_run_findings("r-dead", positive)
        if item.code == "DEAD_WEIGHT_CONTEXT"
    ]
    assert len(dead) == 1 and dead[0].wasted_tokens == 2000 * 3 == 6000
    assert dead[0].evidence["occurrences"] == 4 and dead[0].evidence["segment_tokens"] == 2000
    rows = [
        (1, "small0000001", 1000),
        (2, "small0000001", 1000),
        (3, "small0000001", 1000),
        (4, "gap000000001", 2000),
        (5, "gap000000001", 2000),
        (7, "gap000000001", 2000),
        (8, "two000000001", 2000),
        (9, "two000000001", 2000),
    ]
    negative = [
        _call("r-dead-neg", index, segments=[result(digest, tokens)])
        for index, digest, tokens in rows
    ]
    assert analyze_run_findings("r-dead-neg", negative) == []


def test_load_demo_traces_idempotent_and_complete(tmp_db_path: Path) -> None:
    with TraceStore(tmp_db_path) as store:
        first = load_demo_traces(store)
        second = load_demo_traces(store)
        expected = [BLOAT_RUN_ID, CACHE_RUN_ID]
        assert [s.run_id for s in first] == expected == [s.run_id for s in second]
        assert len(store.list_runs()) == 2
        bloat = store.get_run_detail(BLOAT_RUN_ID)
        assert bloat is not None and bloat.source == "demo" and bloat.status == "completed"
        assert bloat.call_count == 7 and len(bloat.calls) == 7 and bloat.health_score == 34
        assert bloat.diagnosis_status == "completed"
        assert {i.code for i in bloat.findings} == {
            "BLOAT_TOOL_OUTPUT",
            "DEAD_WEIGHT_CONTEXT",
            "LOOP_THRASHING",
        }
        bloat_finding = next(i for i in bloat.findings if i.code == "BLOAT_TOOL_OUTPUT")
        dead = next(i for i in bloat.findings if i.code == "DEAD_WEIGHT_CONTEXT")
        loop = next(i for i in bloat.findings if i.code == "LOOP_THRASHING")
        assert 12000 <= bloat_finding.wasted_tokens <= 16000
        assert dead.evidence["segment_tokens"] == bloat_finding.wasted_tokens
        assert dead.wasted_tokens == bloat_finding.wasted_tokens * 4
        assert dead.evidence["occurrences"] == 5 and bloat_finding.call_index == 3
        assert loop.call_index == 7 and loop.evidence["tool_name"] == "run_pytest"
        assert bloat.latest_diagnosis is not None
        assert bloat.latest_diagnosis.run_id == BLOAT_RUN_ID
        assert len(bloat.latest_diagnosis.root_causes) == 3
        assert len(bloat.latest_diagnosis.recommendations) == 3
        cache = store.get_run_detail(CACHE_RUN_ID)
        assert cache is not None and cache.call_count == 6 and len(cache.calls) == 6
        assert cache.diagnosis_status == "completed" and cache.health_score == 58
        assert [i.code for i in cache.findings] == ["CACHE_BUST"]
        bust = cache.findings[0]
        diff = cache.calls[3].cache_diff
        assert diff is not None and bust.call_index == 4
        assert bust.wasted_tokens == diff.estimated_wasted_tokens
        assert diff.divergence_section == "system"
        assert diff.prev_cache_hit_ratio == pytest.approx(0.91, abs=1e-6)
        assert diff.curr_cache_hit_ratio == 0.0
        assert "09:42:17" in diff.prev_snippet and "09:42:18" in diff.curr_snippet
        assert cache.calls[2].cache_hit_ratio == pytest.approx(0.91, abs=1e-6)
        assert cache.calls[3].cache_hit_ratio == 0.0 and cache.calls[5].cache_hit_ratio > 0.88
        assert cache.latest_diagnosis is not None
        assert cache.latest_diagnosis.root_causes[0].category == "CACHE_BUST"
        raw_last = store.get_last_call_raw(CACHE_RUN_ID)
        assert raw_last is not None and raw_last[1] is not None
        assert "messages" in raw_last[1]
