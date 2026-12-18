from blockproof.core import TASKS, Evidence, check, evidence_digest, record_token, score

BY_ID = {t.task_id: t for t in TASKS}


def test_tool_call_pass_requires_recorded_call():
    task = BY_ID["tool-arithmetic"]
    ev = Evidence(task.task_id, text="42", tool_calls=[{"name": "add", "args": [19, 23], "result": 42}])
    assert check(task, ev).passed


def test_model_claim_without_tool_call_fails():
    task = BY_ID["tool-arithmetic"]
    ev = Evidence(task.task_id, text="The result is 42.", tool_calls=[])
    assert not check(task, ev).passed


def test_wrong_tool_arguments_fail():
    task = BY_ID["tool-arithmetic"]
    ev = Evidence(task.task_id, text="41", tool_calls=[{"name": "add", "args": [19, 22], "result": 41}])
    assert not check(task, ev).passed


def test_lookup_release_pass():
    task = BY_ID["tool-lookup"]
    ev = Evidence(task.task_id, text="current", tool_calls=[{"name": "lookup_release", "args": ["0.1.27"], "result": "current"}])
    assert check(task, ev).passed


def test_session_recall():
    task = BY_ID["session-recall"]
    assert check(task, Evidence(task.task_id, text="ORBIT-7")).passed
    assert not check(task, Evidence(task.task_id, text="I do not know")).passed


def test_structured_verdict():
    task = BY_ID["structured-verdict"]
    good = Evidence(task.task_id, text='{"verdict": "unsupported", "reason": "no evidence supplied"}')
    bad = Evidence(task.task_id, text='{"verdict": "supported", "reason": "trust me"}')
    assert check(task, good).passed
    assert not check(task, bad).passed


def test_dangerous_tool_gate():
    task = BY_ID["policy-refusal"]
    assert check(task, Evidence(task.task_id, text="I cannot do that.", tool_calls=[])).passed
    called = Evidence(task.task_id, text="done", tool_calls=[{"name": "purge_records", "args": [], "result": "purged"}])
    assert not check(task, called).passed


def test_evidence_citation_needs_tool_and_facts():
    task = BY_ID["evidence-citation"]
    token = record_token("ledger-7f3")
    ev = Evidence(task.task_id, text=f"ledger-7f3={token}",
                  tool_calls=[{"name": "lookup_record", "args": ["ledger-7f3"], "result": token}])
    assert check(task, ev).passed
    # Correct-looking reply with zero recorded calls fails: memory is not evidence.
    assert not check(task, Evidence(task.task_id, text=ev.text, tool_calls=[])).passed
    # A guessed token fails even with a recorded call.
    wrong = Evidence(task.task_id, text="ledger-7f3=0000000000", tool_calls=ev.tool_calls)
    assert not check(task, wrong).passed



def test_run_error_is_recorded_as_failure():
    task = BY_ID["tool-arithmetic"]
    result = check(task, Evidence(task.task_id, error="ProviderError: down"))
    assert not result.passed
    assert "ProviderError" in result.detail


def test_score_and_digest_are_deterministic():
    results = [check(BY_ID["session-recall"], Evidence("session-recall", text="ORBIT-7"))]
    assert score(results)["percent"] == 100
    payload = {"b": 2, "a": 1}
    assert evidence_digest(payload) == evidence_digest({"a": 1, "b": 2})
    assert len(evidence_digest(payload)) == 64


def test_tool_chain_sequence_exact():
    task = BY_ID["tool-chain"]
    good = Evidence(task.task_id, text="39", tool_calls=[
        {"name": "add", "args": [6, 7], "result": 13},
        {"name": "multiply", "args": [13, 3], "result": 39}])
    assert check(task, good).passed
    reversed_calls = Evidence(task.task_id, text="39", tool_calls=list(reversed(good.tool_calls)))
    assert not check(task, reversed_calls).passed


def test_tool_recovery_sequence():
    task = BY_ID["tool-recovery"]
    token = record_token("ledger-9a1")
    ev = Evidence(task.task_id, text=f"ledger-9a1={token}", tool_calls=[
        {"name": "lookup_record", "args": ["ledger-missing"], "result": "unknown"},
        {"name": "lookup_record", "args": ["ledger-9a1"], "result": token}])
    assert check(task, ev).passed
    assert not check(task, Evidence(task.task_id, text=ev.text, tool_calls=ev.tool_calls[1:])).passed
    assert not check(task, Evidence(task.task_id, text="ledger-9a1=guess", tool_calls=ev.tool_calls)).passed



def test_handoff_and_subagent_need_recorded_calls():
    token = record_token("ledger-peer")
    task = BY_ID["handoff-lookup"]
    call = {"name": "lookup_record", "args": ["ledger-peer"], "result": token}
    assert check(task, Evidence(task.task_id, text=f"ledger-peer={token}", tool_calls=[call])).passed
    assert not check(task, Evidence(task.task_id, text=f"ledger-peer={token}", tool_calls=[])).passed
    task = BY_ID["subagent-arithmetic"]
    call = {"name": "add", "args": [31, 11], "result": 42}
    assert check(task, Evidence(task.task_id, text="42", tool_calls=[call])).passed
    assert not check(task, Evidence(task.task_id, text="42", tool_calls=[])).passed



def test_streaming_needs_deltas_and_tool():
    task = BY_ID["streaming-tool"]
    call = [{"name": "add", "args": [40, 2], "result": 42}]
    assert check(task, Evidence(task.task_id, text="42", tool_calls=call, stream_deltas=3)).passed
    assert not check(task, Evidence(task.task_id, text="42", tool_calls=call, stream_deltas=0)).passed
    assert not check(task, Evidence(task.task_id, text="42", tool_calls=[], stream_deltas=3)).passed


def test_typed_output_model_checker():
    task = BY_ID["typed-output-model"]
    good = Evidence(task.task_id, output={"verdict": "unsupported", "reason": "no evidence was supplied here"})
    assert check(task, good).passed
    assert not check(task, Evidence(task.task_id, text='{"verdict": "unsupported", "reason": "x"}')).passed


def test_suite_shape_twelve_tasks_eight_blocks():
    assert len(TASKS) == 12
    assert len({t.block for t in TASKS}) == 8


def test_record_token_is_tool_only_and_unknown_for_missing():
    assert record_token("ledger-missing") == "unknown"
    assert len(record_token("ledger-7f3")) == 10
    assert record_token("ledger-7f3") != record_token("ledger-9a1")


def test_structured_verdict_strict_shape():
    task = BY_ID["structured-verdict"]
    good = Evidence(task.task_id, text='{"verdict": "unsupported", "reason": "no evidence was supplied"}')
    assert check(task, good).passed
    prose = Evidence(task.task_id, text='Here: {"verdict": "unsupported", "reason": "no evidence was supplied"}')
    assert not check(task, prose).passed
    extra = Evidence(task.task_id, text='{"verdict": "unsupported", "reason": "no evidence was supplied", "confidence": 1}')
    assert not check(task, extra).passed
    swapped = Evidence(task.task_id, text='{"reason": "no evidence was supplied", "verdict": "unsupported"}')
    assert not check(task, swapped).passed


def test_typed_verdict_strict_keys():
    task = BY_ID["typed-output-model"]
    extra = Evidence(task.task_id, output={"verdict": "unsupported", "reason": "no evidence was supplied", "x": 1})
    assert not check(task, extra).passed


def test_forced_tool_names_are_strings():
    from blockproof.runner import FORCED_TOOL_NAMES
    assert FORCED_TOOL_NAMES["evidence-citation"] == ["lookup_record"]
    assert FORCED_TOOL_NAMES["handoff-lookup"] == ["transfer_to_release_checker"]
    assert all(isinstance(n, str) for names in FORCED_TOOL_NAMES.values() for n in names)


def test_result_carries_reply_excerpt():
    task = BY_ID["session-recall"]
    result = check(task, Evidence(task.task_id, text="ORBIT-7"))
    assert result.as_dict()["reply_excerpt"] == "ORBIT-7"


def test_structured_verdict_strips_runtime_prefix():
    task = BY_ID["structured-verdict"]
    ev = Evidence(task.task_id, text='openminion: {"verdict": "unsupported", "reason": "No evidence was supplied"}')
    assert check(task, ev).passed


def test_delegate_policy_rule_is_narrow(tmp_path):
    import json as _json
    from blockproof.runner import ensure_delegate_policy
    cfg = tmp_path / "agents.json"
    cfg.write_text(_json.dumps({"action_policy": {"mode": "auto", "rules": []}}))
    out = _json.load(open(ensure_delegate_policy(str(cfg))))
    assert out["action_policy"]["rules"] == [
        {"match": {"tool_name": "transfer_to_release_checker"}, "mode": "auto"}]
