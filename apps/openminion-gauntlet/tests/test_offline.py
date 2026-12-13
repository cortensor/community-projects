"""Offline tests: no model key and no network needed."""

from gauntlet import known_issues
from gauntlet.probes import BLOCKS, REGISTRY
from gauntlet.triage import TriageVerdict, _fallback_verdict, redact, render_report, sdk_grep


def test_every_block_has_probes():
    covered = {spec.block for spec in REGISTRY.values()}
    assert covered == set(BLOCKS)
    assert len(REGISTRY) >= 30


def test_registry_is_in_block_order():
    order = [BLOCKS.index(s.block) for s in REGISTRY.values()]
    assert order == sorted(order)


def test_related_issues_exist_in_index():
    if not known_issues.count():
        return
    for spec in REGISTRY.values():
        for number in spec.related_issues:
            assert known_issues.get(number), f"{spec.id} links unknown issue #{number}"


def test_issue_search_ranks_exact_duplicate_first():
    if not known_issues.count():
        return
    top = known_issues.search("typo in forced_tools silently dropped", limit=3)
    assert top and top[0]["number"] == 1104


def test_store_roundtrip(tmp_store):
    tmp_store.create_run("r1", "echo", "echo", "offline")
    tmp_store.save_result(
        "r1",
        {
            "probe_id": "tools.forced_call",
            "block": "tools",
            "title": "t",
            "expect": "e",
            "status": "fail",
            "detail": "d",
            "telemetry": {"tokens": 12, "llm_calls": 2},
            "evidence": {"x": 1},
            "related_issues": [1104],
            "latency_ms": 50,
        },
    )
    tmp_store.update_run("r1", status="done", total=1)
    run = tmp_store.get_run("r1")
    assert run["results"][0]["tokens"] == 12
    assert run["results"][0]["evidence"] == {"x": 1}
    assert tmp_store.list_runs()[0]["counts"] == {"fail": 1}


def test_redact_strips_home_and_keys():
    from pathlib import Path

    text = f"{Path.home()}/x and gsk_abcdefghijklmnopqrstuv and sk-ABCDEFGHIJKLMNOP1234"
    out = redact(text)
    assert str(Path.home()) not in out
    assert "gsk_" not in out and "sk-ABC" not in out


def test_fallback_verdict_uses_linked_issue():
    failure = {
        "probe_id": "tools.forced_typo_signal",
        "status": "fail",
        "title": "A misspelled forced tool name is reported",
        "block": "tools",
        "detail": "Typo was silently ignored",
        "target": "echo",
        "expected": "error",
        "actual": "nothing",
    }
    verdict = _fallback_verdict(failure, "notes mention nothing")
    assert verdict.classification == "known_issue"
    assert verdict.duplicate_of == 1104


def test_render_report_has_maintainer_sections():
    failure = {
        "probe_id": "memory.bundle_rejects_malformed",
        "block": "memory",
        "target": "groq",
        "model": "openai/gpt-oss-20b",
        "network": "centralized",
        "openminion_version": "0.1.26",
        "expected": "ValueError",
        "actual": "accepted",
        "detail": "Malformed bundle accepted",
    }
    verdict = TriageVerdict(
        classification="new_bug", title="T", summary="S", area="memory", repro_steps=["a"]
    )
    text = render_report(failure, verdict, "APPROVE: ok")
    for heading in ("## Environment", "## Steps to reproduce", "## Expected", "## Actual", "## Impact"):
        assert heading in text
    assert "gauntlet run --target groq --probes memory.bundle_rejects_malformed" in text


def test_sdk_grep_finds_public_symbol():
    assert "class AgentRunResult" in sdk_grep("class AgentRunResult")
