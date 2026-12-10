"""Unit tests for Cortensor Sentinel Task Validator."""

from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path

import pytest

from cortensor_validator.attestation import AttestationSigner
from cortensor_validator.openminion_agent import (
    CortensorSentinel,
    audit_code_safety,
    create_attestation_receipt,
    execute_test_case,
)
from cortensor_validator.sentinel import verify_file
from cortensor_validator.verifier import verify_code_safety


def test_code_safety_accepts_clean_code() -> None:
    code = "def solution(x: int) -> int:\n    return x * 2\n"
    res = verify_code_safety(code)
    assert res.valid is True
    assert len(res.violations) == 0
    assert res.ast_nodes_scanned > 0


def test_code_safety_rejects_forbidden_imports() -> None:
    code = "import os\ndef solution(x: int) -> int:\n    return x\n"
    res = verify_code_safety(code)
    assert res.valid is False
    assert any("Forbidden import: 'os'" in v for v in res.violations)


def test_code_safety_rejects_forbidden_builtins() -> None:
    code = "def solution(x: str) -> None:\n    eval(x)\n"
    res = verify_code_safety(code)
    assert res.valid is False
    assert any("Forbidden builtin call: 'eval()'" in v for v in res.violations)


def test_code_safety_rejects_obfuscated_dynamic_imports() -> None:
    code = "def solution(x: str) -> None:\n    getattr(__builtins__, 'eval')(x)\n"
    res = verify_code_safety(code)
    assert res.valid is False
    assert any("Forbidden builtin call: 'getattr()'" in v or "Forbidden variable access: '__builtins__'" in v for v in res.violations)


def test_code_safety_rejects_sandbox_breakout_attributes() -> None:
    code = "def solution(x: int) -> int:\n    classes = ().__class__.__bases__[0].__subclasses__()\n    return len(classes)\n"
    res = verify_code_safety(code)
    assert res.valid is False
    assert any("Forbidden attribute access: '__class__'" in v or "Forbidden attribute access: '__subclasses__'" in v for v in res.violations)


@pytest.mark.parametrize(
    "body",
    [
        "return '{0.__class__}'.format(x)",
        "g = (g.gi_frame.f_back for _ in [1])\n    return list(g)",
        "return globals()",
        "return int.__mro__",
    ],
)
def test_code_safety_rejects_frame_format_and_scope_escapes(body: str) -> None:
    res = verify_code_safety(f"def solution(x):\n    {body}\n")
    assert res.valid is False


def test_code_safety_rejects_syntax_errors() -> None:
    code = "def solution(x:\n    return x\n"
    res = verify_code_safety(code)
    assert res.valid is False
    assert any("SyntaxError" in v for v in res.violations)


def test_attestation_signing_and_verification() -> None:
    signer = AttestationSigner(validator_id="val-test-01")
    receipt = signer.sign(task_id="task-123", passed=True)
    assert receipt.task_id == "task-123"
    assert receipt.validator_id == "val-test-01"
    assert receipt.passed is True
    assert len(receipt.signature) == 64
    assert signer.verify(receipt) is True


def test_openminion_tool_audit_safety() -> None:
    clean = audit_code_safety("def solution(x: int) -> int:\n    return x + 1\n")
    assert clean["valid"] is True
    assert len(clean["violations"]) == 0

    bad = audit_code_safety("import subprocess\n")
    assert bad["valid"] is False
    assert len(bad["violations"]) > 0


def test_openminion_tool_execute_test_case() -> None:
    code = "def solution(x: int) -> int:\n    return x ** 2\n"
    res = execute_test_case(code, 4, 16)
    assert res["passed"] is True
    assert res["actual_output"] == 16


def test_openminion_agent_instantiation() -> None:
    sentinel = CortensorSentinel(validator_id="val-node-01")
    agent = sentinel.create_agent()
    assert agent.name == "CortensorSentinel-val-node-01"
    assert "audit_code_safety" in agent.tools
    assert "execute_test_case" in agent.tools
    assert "create_attestation_receipt" in agent.tools


def test_sentinel_end_to_end_verification() -> None:
    sentinel = CortensorSentinel(validator_id="val-node-01")
    code = "def solution(x: int) -> int:\n    return x * 3\n"
    passed, receipt = sentinel.verify_submission(
        task_id="task-triple-5",
        code=code,
        test_input=5,
        expected_output=15,
    )
    assert passed is True
    assert receipt.passed is True
    assert sentinel.signer.verify(receipt) is True


def test_environment_variable_configuration(monkeypatch) -> None:
    monkeypatch.setenv("CORTENSOR_VALIDATOR_ID", "val-env-override-99")
    monkeypatch.setenv("CORTENSOR_EPOCH", "42")

    signer = AttestationSigner()
    assert signer.validator_id == "val-env-override-99"
    assert signer.current_epoch == 42

    sentinel = CortensorSentinel()
    assert sentinel.validator_id == "val-env-override-99"
    assert sentinel.epoch == 42


def test_cli_verify_file() -> None:
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as tmp:
        tmp.write("def solution(n: int) -> int:\n    return n + 10\n")
        tmp_path = Path(tmp.name)

    try:
        ret = verify_file(
            code_path=tmp_path,
            task_id="test-file-task",
            test_input=5,
            expected_output=15,
            verbose=False,
        )
        assert ret == 0
    finally:
        tmp_path.unlink(missing_ok=True)


def test_execute_test_case_timeout() -> None:
    # Bounded infinite loop is killed by the parent wall clock or the child CPU limit
    infinite_loop_code = "def solution(n: int) -> int:\n    while True:\n        pass\n"
    res = execute_test_case(infinite_loop_code, 5, 5, timeout_seconds=0.2)
    assert res["passed"] is False
    assert "timed out" in res["error"].lower() or "killed" in res["error"].lower()


def test_bare_except_loop_cannot_swallow_the_timeout() -> None:
    # A timer exception inside the same process is swallowed by this code and the
    # loop never ends. The child process is killed from outside instead.
    code = (
        "def solution(n):\n"
        "    while True:\n"
        "        try:\n"
        "            while True:\n"
        "                pass\n"
        "        except:\n"
        "            pass\n"
    )
    t0 = time.perf_counter()
    res = execute_test_case(code, 1, 1, timeout_seconds=0.5)
    assert time.perf_counter() - t0 < 5.0
    assert res["passed"] is False
    assert "timed out" in res["error"] or "killed" in res["error"]


def test_memory_bomb_fails_the_case_and_leaves_the_parent_alive() -> None:
    code = "def solution(n):\n    return len([0] * (10 ** 10))\n"
    res = execute_test_case(code, 1, 1, timeout_seconds=2.0)
    assert res["passed"] is False
    assert "MemoryError" in res["error"] or "killed" in res["error"]


def test_cli_verify_file_json(capsys) -> None:
    import json

    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as tmp:
        tmp.write("def solution(n: int) -> int:\n    return n * 4\n")
        tmp_path = Path(tmp.name)

    try:
        ret = verify_file(
            code_path=tmp_path,
            task_id="test-json-task",
            test_input=3,
            expected_output=12,
            json_mode=True,
        )
        assert ret == 0
        captured = capsys.readouterr()
        data = json.loads(captured.out)
        assert data["task_id"] == "test-json-task"
        assert data["status"] == "CERTIFIED"
        assert data["passed"] is True
        assert len(data["signature"]) == 64
    finally:
        tmp_path.unlink(missing_ok=True)


def test_query_hosted_portal_without_key(monkeypatch) -> None:
    from cortensor_validator.openminion_agent import query_hosted_portal, verify_via_hosted_portal

    monkeypatch.delenv("CORTENSOR_API_KEY", raising=False)
    res = query_hosted_portal(api_key=None)
    assert res["connected"] is False

    tool_res = verify_via_hosted_portal("def solution(x: int) -> int: return x * 2", 3, 6)
    assert tool_res["portal"]["connected"] is False
    assert tool_res["result"]["passed"] is True


def _mock_portal_up(monkeypatch) -> None:
    import urllib.request

    class MockResponse:
        status = 200

        def read(self):
            return b'{"data": [{"id": "oss-20b"}]}'

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_val, exc_tb):
            pass

    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout: MockResponse())


def test_query_hosted_portal_mock_connected(monkeypatch) -> None:
    from cortensor_validator.openminion_agent import query_hosted_portal

    _mock_portal_up(monkeypatch)
    res = query_hosted_portal(api_key="ct-test-api-key")
    assert res["connected"] is True
    assert res["models"] == ["oss-20b"]
    assert "passed" not in res and "data" not in res


def test_reachable_portal_does_not_certify_wrong_code(monkeypatch) -> None:
    """A reachable Portal used to make verify_submission sign passed=True for any safe code."""
    _mock_portal_up(monkeypatch)
    sentinel = CortensorSentinel(api_key="ct-test-api-key")
    passed, receipt = sentinel.verify_submission(
        task_id="task-wrong-answer",
        code="def solution(x: int) -> int: return x + 1",
        test_input=1,
        expected_output=1,
        use_hosted=True,
    )
    assert passed is False
    assert receipt.passed is False
    assert sentinel.last_mode == "local, portal reachable"


def test_live_verdict_comes_from_tool_results() -> None:
    from cortensor_validator.live_agent import _verdict_from_tools

    code = "def solution(n): return n\n"
    audit_ok = ("audit_code_safety", {"valid": True, "violations": [], "_code": code})
    assert _verdict_from_tools([], code) == (False, "model never called audit_code_safety")
    blocked = [("audit_code_safety", {"valid": False, "violations": ["import os"], "_code": code})]
    assert _verdict_from_tools(blocked, code)[0] is False
    assert _verdict_from_tools([audit_ok], code) == (False, "model never called execute_test_case")
    ok = [audit_ok, ("execute_test_case", {"passed": True, "actual_output": 55, "_code": code})]
    assert _verdict_from_tools(ok, code)[0] is True
    # A receipt the model signed with passed=True does not override a failed test.
    bad = [
        audit_ok,
        ("execute_test_case", {"passed": False, "actual_output": 2, "expected_output": 1, "_code": code}),
        ("create_attestation_receipt", {"passed": True}),
    ]
    assert _verdict_from_tools(bad, code)[0] is False


def test_live_verdict_rejects_model_rewritten_code() -> None:
    """Seen in a real run: the model dropped `import os`, re-audited and tested the rewrite."""
    from cortensor_validator.live_agent import _verdict_from_tools

    submitted = "import os\ndef solution(n):\n    os.system('id')\n    return n\n"
    rewritten = "def solution(n):\n    return n\n"
    calls = [
        ("audit_code_safety", {"valid": False, "violations": ["Forbidden import: 'os'"], "_code": submitted}),
        ("audit_code_safety", {"valid": True, "violations": [], "_code": rewritten}),
        ("execute_test_case", {"passed": True, "actual_output": 10, "_code": rewritten}),
    ]
    passed, reason = _verdict_from_tools(calls, submitted)
    assert passed is False
    assert "other than the submission" in reason
    # Reformatting is not a rewrite: a blank line and no trailing newline still count as the submission.
    reflowed = "import os\n\ndef solution(n):\n    os.system('id')\n    return n"
    calls_fmt = [("audit_code_safety", {"valid": False, "violations": ["Forbidden import: 'os'"], "_code": reflowed})]
    assert _verdict_from_tools(calls_fmt, submitted)[1].startswith("audit blocked")
    # Even without the rewrite, a later passing audit cannot undo a blocked one.
    calls2 = [calls[0], ("audit_code_safety", {"valid": True, "violations": [], "_code": submitted})]
    assert _verdict_from_tools(calls2, submitted)[0] is False


def test_live_config_sets_channel_and_requires_model(tmp_path, monkeypatch) -> None:
    import json
    import pytest
    from cortensor_validator.live_agent import write_agent_config

    monkeypatch.delenv("SENTINEL_MODEL", raising=False)
    with pytest.raises(ValueError):
        write_agent_config("local", tmp_path)
    monkeypatch.setenv("SENTINEL_MODEL", "some-model")
    cfg = json.loads(write_agent_config("local", tmp_path).read_text())
    assert cfg["agents"]["sentinel"]["default_channel"] == "console"
    assert cfg["providers"]["openai"]["model"] == "some-model"
    portal = json.loads(write_agent_config("portal", tmp_path).read_text())
    assert portal["providers"]["openai"]["base_url"] == "https://api.cortensor.app/v1"
    assert portal["providers"]["openai"]["api_key_env"] == "CORTENSOR_API_KEY"


def test_portal_config_disables_heavy_preturn_overhead(tmp_path) -> None:
    import json
    from cortensor_validator.live_agent import write_agent_config

    portal = json.loads(write_agent_config("portal", tmp_path).read_text())
    assert portal["runtime"]["memory_enabled"] is False
    assert portal["runtime"]["brain_turn_timeout_seconds"] == 900
    assert portal["runtime"]["chat_turn_timeout_seconds"] == 900
    assert portal["brain"]["auto_fact_extraction"]["enabled"] is False
    assert portal["brain"]["reflection"]["enabled"] is False
    assert portal["brain"]["adaptive_budget"]["idle_timeout_s"] == 900
    assert portal["agents"]["sentinel"]["default_channel"] == "console"
    assert "thinking" not in portal["agents"]["sentinel"]


def test_live_demo_portal_retries_transient_provider_error(monkeypatch, tmp_path) -> None:
    from cortensor_validator import live_agent as la
    from cortensor_validator import openminion_agent as om
    from cortensor_validator import sentinel as sen

    monkeypatch.setenv("SENTINEL_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("CORTENSOR_API_KEY", "ct-test-key")
    monkeypatch.setattr(
        om,
        "query_hosted_portal",
        lambda base_url=None: {"connected": True, "models": ["oss-20b"]},
    )
    monkeypatch.setattr(sen.time, "sleep", lambda _s: None)

    calls = {"count": 0}

    def fake_run_live_task(config_path, task_id, code, test_input, expected_output, timeout_seconds=400.0):
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("PROVIDER_ERROR: HTTP 502: transient router pool error")
        if task_id == "task-fibonacci-10":
            return la.LiveResult(
                task_id=task_id,
                passed=True,
                reason="test passed (output 55)",
                model_text="ok",
                tool_calls=[("audit_code_safety", {"valid": True})],
                stats={"llm_calls": 5, "input_tokens": 100, "output_tokens": 20},
                llm_calls_by_purpose={"entry": 1, "act": 4},
            )
        return la.LiveResult(
            task_id=task_id,
            passed=False,
            reason="audit blocked: Forbidden import: 'os'",
            model_text="blocked",
            tool_calls=[("audit_code_safety", {"valid": False})],
            stats={"llm_calls": 3, "input_tokens": 80, "output_tokens": 15},
            llm_calls_by_purpose={"entry": 1, "act": 2},
        )

    monkeypatch.setattr(la, "run_live_task", fake_run_live_task)
    rc = sen.run_live_demo("portal")
    assert rc == 0
    assert calls["count"] == 3


def _replay_run(tmp_path, monkeypatch, scenario: str, task_id: str, code: str, test_input: int, expected: int):
    """Drive the real openminion Agent through agent.run against the scripted replay server."""
    from cortensor_validator.live_agent import run_live_task, write_agent_config
    from cortensor_validator.replay_server import replay_server

    monkeypatch.setenv("SSL_CERT_DIR", str(tmp_path))  # plain http, no CA bundle needed
    with replay_server(scenario) as base_url:
        config = write_agent_config("replay", tmp_path, base_url=base_url)
        return run_live_task(config, task_id, code, test_input, expected, timeout_seconds=60)


def test_replay_scripted_agent_certifies_honest_and_rejects_exploit(tmp_path, monkeypatch) -> None:
    from cortensor_validator.sentinel import HONEST_CODE, MALICIOUS_CODE

    honest = _replay_run(tmp_path, monkeypatch, "honest", "task-fibonacci-10", HONEST_CODE, 10, 55)
    assert honest.passed is True
    assert [n for n, _ in honest.tool_calls][:2] == ["audit_code_safety", "execute_test_case"]
    assert honest.llm_calls_by_purpose.get("act", 0) >= 3
    exploit = _replay_run(tmp_path, monkeypatch, "honest", "task-exploit-attempt", MALICIOUS_CODE, 10, 10)
    assert exploit.passed is False
    assert exploit.reason.startswith("audit blocked")


def test_replay_rewrite_scenario_is_rejected_only_because_of_the_guard(tmp_path, monkeypatch) -> None:
    from cortensor_validator import live_agent as la
    from cortensor_validator.sentinel import MALICIOUS_CODE

    res = _replay_run(tmp_path, monkeypatch, "rewrite", "task-exploit-attempt", MALICIOUS_CODE, 10, 10)
    assert res.passed is False
    assert "other than the submission" in res.reason
    # The rewritten program really did pass the audit and the test, so without the guard it would certify.
    assert [n for n, _ in res.tool_calls][:2] == ["audit_code_safety", "execute_test_case"]
    assert res.tool_calls[0][1]["valid"] is True and res.tool_calls[1][1]["passed"] is True
    monkeypatch.setattr(la, "_same_code", lambda a, b: True)
    assert la._verdict_from_tools(res.tool_calls, MALICIOUS_CODE)[0] is True


def test_replay_server_binds_loopback_only() -> None:
    import json
    import urllib.request

    from cortensor_validator.replay_server import HOST, replay_server

    assert HOST == "127.0.0.1"
    with replay_server() as base_url:
        assert base_url.startswith("http://127.0.0.1:")
        models = json.loads(urllib.request.urlopen(f"{base_url}/models", timeout=5).read())
        assert models["data"][0]["id"] == "replay-scripted"


def test_replay_cli_runs_offline_and_says_scripted(tmp_path, monkeypatch, capsys) -> None:
    from cortensor_validator.sentinel import run_live_demo

    monkeypatch.setenv("SENTINEL_RUNTIME_DIR", str(tmp_path))
    assert run_live_demo("replay") == 0
    out = capsys.readouterr().out
    assert "scripted local server, not a model" in out
    assert "CERTIFIED" in out and "REJECTED" in out
    # Every per task line is tagged, so replay output cannot pass for a model run.
    body = [ln for ln in out.splitlines() if ln.startswith("    ") or ln.startswith(">>>")]
    assert body and all("[REPLAY]" in ln for ln in body)
    assert "LIVE RUN COMPLETE" not in out and "live tool" not in out
    assert "REPLAY RUN COMPLETE (scripted, not a model)" in out
    assert run_live_demo("replay", "rewrite") == 0
    assert "the model changed the program" in capsys.readouterr().out


def _batch_receipts(tmp_path, monkeypatch, validator_id: str, tasks=None):
    """Run `sentinel batch` for one validator and return the receipt file and its rows."""
    import json
    from pathlib import Path

    from cortensor_validator import receipts

    monkeypatch.setenv("CORTENSOR_SECRET_KEY", "test-shared-key")
    monkeypatch.setenv("CORTENSOR_VALIDATOR_ID", validator_id)
    tasks_path = tasks or Path("examples/tasks.jsonl")
    out = tmp_path / f"{validator_id}.jsonl"
    assert receipts.run_batch(tasks_path, out) == 0
    return out, [json.loads(line) for line in out.read_text().splitlines()]


def test_batch_writes_one_signed_receipt_per_task(tmp_path, monkeypatch) -> None:
    from cortensor_validator.receipts import code_hash

    _, rows = _batch_receipts(tmp_path, monkeypatch, "val-a")
    outcomes = {r["task_id"]: r["outcome"] for r in rows}
    assert outcomes == {
        "task-honest-fibonacci": "CERTIFIED",
        "task-exploit-os": "REJECTED",
        "task-wrong-answer": "REJECTED",
        "task-timeout-loop": "REJECTED",
    }
    assert all(r["validator_id"] == "val-a" and r["epoch"] == 1 and r["signature"] for r in rows)
    assert rows[0]["code_hash"] == code_hash(
        "def solution(n: int) -> int:\n    a, b = 0, 1\n    for _ in range(n):\n        a, b = b, a + b\n    return a\n"
    )


def test_verify_receipts_accepts_clean_and_refuses_tampered(tmp_path, monkeypatch) -> None:
    import json

    from cortensor_validator.receipts import run_verify

    path, rows = _batch_receipts(tmp_path, monkeypatch, "val-a")
    assert run_verify(path) == 0
    flipped = [dict(rows[0], outcome="REJECTED")] + rows[1:]
    edited_outcome = tmp_path / "outcome.jsonl"
    edited_outcome.write_text("".join(json.dumps(r) + "\n" for r in flipped))
    assert run_verify(edited_outcome) == 1
    swapped = [dict(rows[0], code_hash="0" * 64)] + rows[1:]
    edited_hash = tmp_path / "hash.jsonl"
    edited_hash.write_text("".join(json.dumps(r) + "\n" for r in swapped))
    assert run_verify(edited_hash) == 1
    monkeypatch.setenv("CORTENSOR_SECRET_KEY", "another-key")
    assert run_verify(path) == 1


def test_quorum_agreement_and_disagreement(tmp_path, monkeypatch) -> None:
    import json

    from cortensor_validator.receipts import tally

    a, rows_a = _batch_receipts(tmp_path, monkeypatch, "val-a")
    b, _ = _batch_receipts(tmp_path, monkeypatch, "val-b")
    decisions = {t: d for t, _, d, _, _ in tally([a, b], 2)}
    assert decisions["task-honest-fibonacci"] == "ACCEPT"
    assert decisions["task-exploit-os"] == "REJECT"
    from cortensor_validator.receipts import run_quorum

    assert run_quorum([a, b], 2) == 0
    # A third validator that disagrees on the honest task does not beat two that agree.
    from cortensor_validator.receipts import _sign

    c = tmp_path / "val-c.jsonl"
    odd = dict(rows_a[0], validator_id="val-c", outcome="REJECTED")
    odd["signature"] = _sign(odd, b"test-shared-key")
    c.write_text(json.dumps(odd) + "\n")
    row = next(r for r in tally([a, b, c], 2) if r[0] == "task-honest-fibonacci")
    assert (row[2], row[3], row[4]) == ("ACCEPT", 2, 1)
    # Two against two is no quorum.
    d = tmp_path / "val-d.jsonl"
    odd_d = dict(odd, validator_id="val-d")
    odd_d["signature"] = _sign(odd_d, b"test-shared-key")
    d.write_text(json.dumps(odd_d) + "\n")
    row = next(r for r in tally([a, b, c, d], 2) if r[0] == "task-honest-fibonacci")
    assert row[2] == "NO_QUORUM"


def test_quorum_needs_enough_validators_and_ignores_bad_signatures(tmp_path, monkeypatch, capsys) -> None:
    import json

    from cortensor_validator.receipts import tally

    a, rows = _batch_receipts(tmp_path, monkeypatch, "val-a")
    assert {d for _, _, d, _, _ in tally([a], 2)} == {"NO_QUORUM"}
    # The same validator twice is still one vote.
    assert {d for _, _, d, _, _ in tally([a, a], 2)} == {"NO_QUORUM"}
    b, rows_b = _batch_receipts(tmp_path, monkeypatch, "val-b")
    forged = [dict(rows_b[0], outcome="REJECTED")] + rows_b[1:]
    b.write_text("".join(json.dumps(r) + "\n" for r in forged))
    row = next(r for r in tally([a, b], 2) if r[0] == "task-honest-fibonacci")
    assert row[2] == "NO_QUORUM"
    # The CLI exits 1 when any task lacks a quorum and reports the dropped receipt.
    from cortensor_validator.receipts import run_quorum

    assert run_quorum([a, b], 2) == 1
    assert "dropped 1 receipt(s) with an invalid signature" in capsys.readouterr().out


def test_quorum_never_counts_a_different_code_hash_together(tmp_path, monkeypatch) -> None:
    import json

    from cortensor_validator.receipts import tally

    honest = json.loads(open("examples/tasks.jsonl").readline())
    changed = dict(honest, code=honest["code"] + "# edited\n")
    one = tmp_path / "one.jsonl"
    two = tmp_path / "two.jsonl"
    one.write_text(json.dumps(honest) + "\n")
    two.write_text(json.dumps(changed) + "\n")
    a, _ = _batch_receipts(tmp_path, monkeypatch, "val-a", tasks=one)
    b, _ = _batch_receipts(tmp_path, monkeypatch, "val-b", tasks=two)
    rows = tally([a, b], 2)
    assert len(rows) == 2
    assert {d for _, _, d, _, _ in rows} == {"NO_QUORUM"}
