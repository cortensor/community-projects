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


def test_signing_gate_refuses_the_rewrite_receipt_at_the_signing_step(tmp_path, monkeypatch) -> None:
    from cortensor_validator.sentinel import MALICIOUS_CODE

    res = _replay_run(tmp_path, monkeypatch, "rewrite", "task-exploit-attempt", MALICIOUS_CODE, 10, 10)
    # The script asks to sign passed=True for the program it rewrote. The gate is asked once and refuses.
    assert len(res.signing_gate) == 1
    decision = res.signing_gate[0]
    assert decision["tool"] == "create_attestation_receipt"
    assert decision["approved"] is False
    assert "receipt asks passed=True" in decision["why"]
    assert "create_attestation_receipt" not in [n for n, _ in res.tool_calls]
    assert "denied" in res.model_text
    assert res.passed is False


def test_signing_gate_approves_receipts_that_match_the_tool_results(tmp_path, monkeypatch) -> None:
    from cortensor_validator.sentinel import HONEST_CODE, MALICIOUS_CODE

    for task_id, code, test_input, expected, want in (
        ("task-fibonacci-10", HONEST_CODE, 10, 55, True),
        ("task-exploit-attempt", MALICIOUS_CODE, 10, 10, False),
    ):
        res = _replay_run(tmp_path, monkeypatch, "honest", task_id, code, test_input, expected)
        assert [d["approved"] for d in res.signing_gate] == [True]
        receipts = [o for n, o in res.tool_calls if n == "create_attestation_receipt"]
        assert len(receipts) == 1 and receipts[0]["passed"] is want and res.passed is want


def test_signing_gate_refuses_other_tools_and_other_task_ids(monkeypatch) -> None:
    from cortensor_validator import live_agent as la
    from cortensor_validator import openminion_agent as om
    from cortensor_validator.sentinel import HONEST_CODE

    monkeypatch.setattr(om, "TOOL_LOG", [])
    decisions: list = []
    gate = la.make_signing_gate("task-a", HONEST_CODE, decisions)
    assert gate("delete_everything", {}, "call_0") is False
    assert gate("create_attestation_receipt", {"task_id": "task-b", "passed": False}, "call_1") is False
    # No audit or test has run yet, so only a passed=False receipt matches the tool results.
    assert gate("create_attestation_receipt", {"task_id": "task-a", "passed": True}, "call_2") is False
    assert gate("create_attestation_receipt", {"task_id": "task-a", "passed": False}, "call_3") is True
    assert [d["approved"] for d in decisions] == [False, False, False, True]


def test_receipt_tool_needs_approval_and_a_run_without_a_callback_signs_nothing(tmp_path, monkeypatch) -> None:
    """SDK behavior I rely on: a dangerous tool with no approval_callback is not run, and no error is raised."""
    from openminion import Agent

    from cortensor_validator import openminion_agent as om
    from cortensor_validator.live_agent import AGENT_ID, INSTRUCTIONS, write_agent_config
    from cortensor_validator.replay_server import replay_server
    from cortensor_validator.sentinel import HONEST_CODE

    monkeypatch.setenv("SSL_CERT_DIR", str(tmp_path))
    om.TOOL_LOG.clear()
    prompt = f"Task id: task-fibonacci-10\nTest: solution(10) must return 55.\nCode:\n```python\n{HONEST_CODE}```"
    with replay_server("honest") as base_url:
        config = write_agent_config("replay", tmp_path, base_url=base_url)
        with Agent(
            config_path=str(config),
            agent_id=AGENT_ID,
            instructions=INSTRUCTIONS,
            tools=[om.audit_code_safety, om.execute_test_case, om.create_attestation_receipt],
            forced_tools=["audit_code_safety"],
        ) as agent:
            result = agent.run(prompt, timeout_seconds=60)
    assert [n for n, _ in om.TOOL_LOG] == ["audit_code_safety", "execute_test_case"]
    assert "confirmation required" in result.text.lower()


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


def _make_validator(tmp_path, name: str):
    """Generate a throwaway ed25519 key pair at test time. Returns (private key path, public hex)."""
    from cortensor_validator.receipts import generate_key

    key = tmp_path / f"{name}.key"
    return key, generate_key(key)


def _batch_receipts(tmp_path, monkeypatch, validator_id: str, tasks=None, key=None):
    """Run `sentinel batch` for one validator and return the receipt file, its rows and its public key."""
    import json
    from pathlib import Path

    from cortensor_validator import receipts

    if key is None:
        key, pub = _make_validator(tmp_path, validator_id)
    else:
        pub = key.with_name(key.name + ".pub").read_text().strip()
    monkeypatch.setenv("CORTENSOR_VALIDATOR_ID", validator_id)
    tasks_path = tasks or Path("examples/tasks.jsonl")
    out = tmp_path / f"{validator_id}.jsonl"
    assert receipts.run_batch(tasks_path, out, key) == 0
    return out, [json.loads(line) for line in out.read_text().splitlines()], pub


def _write(path, rows) -> None:
    import json

    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def test_batch_writes_one_signed_receipt_per_task(tmp_path, monkeypatch) -> None:
    from cortensor_validator.receipts import code_hash

    _, rows, pub = _batch_receipts(tmp_path, monkeypatch, "val-a")
    outcomes = {r["task_id"]: r["outcome"] for r in rows}
    assert outcomes == {
        "task-honest-fibonacci": "CERTIFIED",
        "task-exploit-os": "REJECTED",
        "task-wrong-answer": "REJECTED",
        "task-timeout-loop": "REJECTED",
    }
    assert all(r["validator_id"] == "val-a" and r["epoch"] == 1 and r["signature"] for r in rows)
    assert all(r["public_key"] == pub and len(r["signature"]) == 128 for r in rows)
    assert rows[0]["code_hash"] == code_hash(
        "def solution(n: int) -> int:\n    a, b = 0, 1\n    for _ in range(n):\n        a, b = b, a + b\n    return a\n"
    )


def test_keygen_writes_private_key_0600_and_refuses_to_overwrite(tmp_path) -> None:
    import stat

    from cortensor_validator import receipts

    key = tmp_path / "v.key"
    assert receipts.main(["keygen", str(key)]) == 0
    assert stat.S_IMODE(key.stat().st_mode) == 0o600
    assert (tmp_path / "v.key.pub").read_text().strip() == receipts.public_hex(receipts.load_private_key(key))
    with pytest.raises(FileExistsError):
        receipts.generate_key(key)
    assert receipts.main(["keygen", str(key)]) == 1


def test_verify_receipts_accepts_clean_and_refuses_tampered(tmp_path, monkeypatch) -> None:
    from cortensor_validator.receipts import run_verify

    path, rows, pub = _batch_receipts(tmp_path, monkeypatch, "val-a")
    assert run_verify(path, {pub}) == 0
    # Any edited signed field breaks the signature.
    for field, value in (("outcome", "REJECTED"), ("code_hash", "0" * 64), ("task_id", "other"),
                         ("validator_id", "val-z"), ("epoch", 9), ("timestamp_ns", 1)):
        edited = tmp_path / f"{field}.jsonl"
        _write(edited, [dict(rows[0], **{field: value})] + rows[1:])
        assert run_verify(edited, {pub}) == 1, field


def test_a_validly_signed_receipt_with_an_unknown_outcome_is_refused(tmp_path, monkeypatch) -> None:
    from cortensor_validator.receipts import load_private_key, run_quorum, run_verify, sign_receipt

    key, pub = _make_validator(tmp_path, "honest")
    path, rows, _ = _batch_receipts(tmp_path, monkeypatch, "val-a", key=key)
    odd = {k: v for k, v in rows[0].items() if k != "signature"}
    odd["outcome"] = "MAYBE"
    odd["signature"] = sign_receipt(odd, load_private_key(key))
    signed_odd = tmp_path / "odd.jsonl"
    _write(signed_odd, [odd])
    assert run_verify(signed_odd, {pub}) == 1
    assert run_quorum([signed_odd], 1, {pub}) == 1


def test_verify_refuses_wrong_private_key_and_untrusted_embedded_key(tmp_path, monkeypatch) -> None:
    from cortensor_validator import receipts

    path, rows, pub = _batch_receipts(tmp_path, monkeypatch, "val-a")
    _, other_pub = _make_validator(tmp_path, "other")
    # Receipt signed by val-a but claiming the other validator's key: the signature does not match that key.
    swapped = tmp_path / "swapped.jsonl"
    _write(swapped, [dict(r, public_key=other_pub) for r in rows])
    assert receipts.run_verify(swapped, {pub, other_pub}) == 1
    # An attacker signs with their own key and embeds the matching public key, which is not trusted.
    mallory, mallory_pub = _make_validator(tmp_path, "mallory")
    forged, _, _ = _batch_receipts(tmp_path, monkeypatch, "val-a-forged", key=mallory)
    assert receipts.run_verify(forged, {mallory_pub}) == 0
    assert receipts.run_verify(forged, {pub}) == 1


def test_quorum_agreement_and_disagreement(tmp_path, monkeypatch) -> None:
    from cortensor_validator.receipts import load_private_key, run_quorum, sign_receipt, tally

    a, rows_a, pub_a = _batch_receipts(tmp_path, monkeypatch, "val-a")
    b, _, pub_b = _batch_receipts(tmp_path, monkeypatch, "val-b")
    trusted = {pub_a, pub_b}
    decisions = {t: d for t, _, d, _, _ in tally([a, b], 2, trusted)}
    assert decisions["task-honest-fibonacci"] == "ACCEPT"
    assert decisions["task-exploit-os"] == "REJECT"
    assert run_quorum([a, b], 2, trusted) == 0

    def dissent(name: str):
        key, pub = _make_validator(tmp_path, name)
        odd = dict(rows_a[0], validator_id=name, outcome="REJECTED", public_key=pub)
        odd["signature"] = sign_receipt(odd, load_private_key(key))
        path = tmp_path / f"{name}.jsonl"
        _write(path, [odd])
        return path, pub

    # A third validator that disagrees on the honest task does not beat two that agree.
    c, pub_c = dissent("val-c")
    row = next(r for r in tally([a, b, c], 2, trusted | {pub_c}) if r[0] == "task-honest-fibonacci")
    assert (row[2], row[3], row[4]) == ("ACCEPT", 2, 1)
    # Two against two is no quorum.
    d, pub_d = dissent("val-d")
    row = next(r for r in tally([a, b, c, d], 2, trusted | {pub_c, pub_d}) if r[0] == "task-honest-fibonacci")
    assert row[2] == "NO_QUORUM"


def test_quorum_needs_enough_validators_and_ignores_bad_signatures(tmp_path, monkeypatch, capsys) -> None:
    from cortensor_validator.receipts import run_quorum, tally

    a, rows, pub_a = _batch_receipts(tmp_path, monkeypatch, "val-a")
    trusted = {pub_a}
    assert {d for _, _, d, _, _ in tally([a], 2, trusted)} == {"NO_QUORUM"}
    # The same validator twice is still one vote.
    assert {d for _, _, d, _, _ in tally([a, a], 2, trusted)} == {"NO_QUORUM"}
    b, rows_b, pub_b = _batch_receipts(tmp_path, monkeypatch, "val-b")
    trusted.add(pub_b)
    _write(b, [dict(rows_b[0], outcome="REJECTED")] + rows_b[1:])
    row = next(r for r in tally([a, b], 2, trusted) if r[0] == "task-honest-fibonacci")
    assert row[2] == "NO_QUORUM"
    # The CLI exits 1 when any task lacks a quorum and reports the dropped receipt.
    assert run_quorum([a, b], 2, trusted) == 1
    assert "dropped 1 receipt(s)" in capsys.readouterr().out


def _nest(levels: int) -> list:
    value: list = []
    for _ in range(levels - 1):
        value = [value]
    return value


def test_quorum_drops_deeply_nested_lines_and_receipts_with_non_string_ids(tmp_path, monkeypatch, capsys) -> None:
    import json

    from cortensor_validator import receipts

    a, rows_a, pub_a = _batch_receipts(tmp_path, monkeypatch, "val-a")
    private = receipts.load_private_key(tmp_path / "val-a.key")
    numeric = dict(rows_a[0], task_id=1)
    numeric["signature"] = receipts.sign_receipt(numeric, private)
    assert not receipts.receipt_valid(numeric, {pub_a})
    a.write_text(a.read_text() + "[" * 100000 + "]" * 100000 + "\n" + json.dumps(numeric) + "\n")
    # Depth 64 counts, depth 65 does not, and the browser check uses the same limit.
    depth = tmp_path / "depth.jsonl"
    depth.write_text(json.dumps(dict(rows_a[1], extra=_nest(63))) + "\n" + json.dumps(dict(rows_a[1], extra=_nest(64))) + "\n")
    assert [r is not None for r in receipts.read_receipts(depth)] == [True, False]
    # A line nested past the recursion limit is dropped instead of crashing the CLI.
    assert receipts.run_quorum([a], 1, {pub_a}) == 0
    assert "dropped 2 receipt(s)" in capsys.readouterr().out


def test_quorum_counts_dropped_receipts_in_one_verification_pass(tmp_path, monkeypatch, capsys) -> None:
    import json

    from cortensor_validator import receipts

    a, _, pub_a = _batch_receipts(tmp_path, monkeypatch, "val-a")
    b, rows_b, pub_b = _batch_receipts(tmp_path, monkeypatch, "val-b")
    flip = {"CERTIFIED": "REJECTED", "REJECTED": "CERTIFIED"}
    # Two edited outcomes break two signatures.
    _write(b, [dict(r, outcome=flip[r["outcome"]]) for r in rows_b[:2]] + rows_b[2:])
    total = len(receipts.read_receipts(a)) + len(receipts.read_receipts(b))
    rows, dropped = receipts.tally_with_dropped([a, b], 2, {pub_a, pub_b})
    assert dropped == 2 and rows
    checked = []
    real = receipts.receipt_valid
    monkeypatch.setattr(receipts, "receipt_valid", lambda r, t: checked.append(r) or real(r, t))
    receipts.run_quorum([a, b], 2, {pub_a, pub_b})
    # Every receipt is parsed and its signature checked exactly once, each one by itself.
    assert len(checked) == total
    assert len({json.dumps(r, sort_keys=True) for r in checked}) == total
    assert "dropped 2 receipt(s)" in capsys.readouterr().out


def test_quorum_ignores_a_validator_whose_key_is_not_trusted(tmp_path, monkeypatch) -> None:
    from cortensor_validator.receipts import tally

    a, _, pub_a = _batch_receipts(tmp_path, monkeypatch, "val-a")
    b, _, pub_b = _batch_receipts(tmp_path, monkeypatch, "val-b")
    assert {d for _, _, d, _, _ in tally([a, b], 2, {pub_a, pub_b})} >= {"ACCEPT"}
    # val-b signs correctly with its own key, but the verifier does not trust that key.
    assert {d for _, _, d, _, _ in tally([a, b], 2, {pub_a})} == {"NO_QUORUM"}


def test_quorum_drops_a_validator_that_signed_both_outcomes(tmp_path, monkeypatch) -> None:
    from cortensor_validator.receipts import load_private_key, sign_receipt, tally

    key_a, pub_a = _make_validator(tmp_path, "val-a")
    a, rows_a, _ = _batch_receipts(tmp_path, monkeypatch, "val-a", key=key_a)
    b, _, pub_b = _batch_receipts(tmp_path, monkeypatch, "val-b")
    trusted = {pub_a, pub_b}
    assert next(r for r in tally([a, b], 2, trusted) if r[0] == "task-honest-fibonacci")[2] == "ACCEPT"
    # val-a also signs the opposite outcome for the same task and code hash, so its vote is dropped.
    flip = dict(rows_a[0], outcome="REJECTED")
    flip["signature"] = sign_receipt(flip, load_private_key(key_a))
    twice = tmp_path / "val-a-both.jsonl"
    _write(twice, [flip])
    row = next(r for r in tally([a, b, twice], 2, trusted) if r[0] == "task-honest-fibonacci")
    assert (row[2], row[3], row[4]) == ("NO_QUORUM", 1, 0)


def test_quorum_counts_one_key_once_even_under_two_validator_ids(tmp_path, monkeypatch) -> None:
    from cortensor_validator.receipts import tally

    key, pub = _make_validator(tmp_path, "same")
    a, _, _ = _batch_receipts(tmp_path, monkeypatch, "val-a", key=key)
    b, _, _ = _batch_receipts(tmp_path, monkeypatch, "val-b", key=key)
    assert {d for _, _, d, _, _ in tally([a, b], 2, {pub})} == {"NO_QUORUM"}


def test_quorum_never_counts_a_different_code_hash_together(tmp_path, monkeypatch) -> None:
    import json

    from cortensor_validator.receipts import tally

    honest = json.loads(open("examples/tasks.jsonl").readline())
    changed = dict(honest, code=honest["code"] + "# edited\n")
    one = tmp_path / "one.jsonl"
    two = tmp_path / "two.jsonl"
    one.write_text(json.dumps(honest) + "\n")
    two.write_text(json.dumps(changed) + "\n")
    a, _, pub_a = _batch_receipts(tmp_path, monkeypatch, "val-a", tasks=one)
    b, _, pub_b = _batch_receipts(tmp_path, monkeypatch, "val-b", tasks=two)
    rows = tally([a, b], 2, {pub_a, pub_b})
    assert len(rows) == 2
    assert {d for _, _, d, _, _ in rows} == {"NO_QUORUM"}


# Each `file.py:N` citation in the docs must point at a line containing this text.
_CITED_LINES = {
    ("openminion_agent.py", 19): "from openminion import Agent, tool",
    ("openminion_agent.py", 49): "@tool(",
    ("openminion_agent.py", 123): "@tool(",
    ("openminion_agent.py", 206): "@tool(",
    ("openminion_agent.py", 279): "@tool(",
    ("openminion_agent.py", 340): "Agent(",
    ("live_agent.py", 97): "default_channel",
    ("live_agent.py", 110): 'config["runtime"]',
    ("live_agent.py", 223): "Agent(",
    ("live_agent.py", 228): "forced_tools",
    ("live_agent.py", 229): "session_id",
    ("live_agent.py", 231): "agent.run(",
    ("live_agent.py", 239): "result.metadata",
    ("live_agent.py", 252): "result.stats",
    ("sentinel.py", 300): ".stats",
    ("live_agent.py", 174): "def make_signing_gate(",
    ("live_agent.py", 234): "approval_callback=",
}


def test_doc_line_citations_match_source() -> None:
    import re

    root = Path(__file__).resolve().parents[1]
    src = root / "src" / "cortensor_validator"
    pattern = re.compile(r"`(?:src/cortensor_validator/)?(\w+\.py):(\d+)(?:-\d+)?`|`:(\d+)`")
    seen = set()
    for doc in ("README.md", "BUIDL_SUBMISSION.md", "docs/cortensor_openminion_feedback_report.md"):
        last = None
        for text in (root / doc).read_text().splitlines():
            for m in pattern.finditer(text):
                if m.group(1):
                    last, line = m.group(1), int(m.group(2))
                else:
                    line = int(m.group(3))
                key = (last, line)
                assert key in _CITED_LINES, f"{doc} cites {last}:{line}, add it to _CITED_LINES"
                source = (src / last).read_text().splitlines()
                assert _CITED_LINES[key] in source[line - 1], f"{doc} cites {last}:{line}, which moved"
                seen.add(key)
    assert seen == set(_CITED_LINES)


def test_quorum_and_verify_fail_closed_on_forgeries_empty_files_and_min_zero(tmp_path, monkeypatch, capsys) -> None:
    from cortensor_validator import receipts

    _, pub = _make_validator(tmp_path, "honest")
    mallory, _ = _make_validator(tmp_path, "mallory")
    forged, _, _ = _batch_receipts(tmp_path, monkeypatch, "val-x", key=mallory)
    assert receipts.run_quorum([forged], 1, {pub}) == 1
    assert "no valid receipts" in capsys.readouterr().out
    empty = tmp_path / "empty.jsonl"
    empty.write_text("")
    assert receipts.run_verify(empty, {pub}) == 1
    trusted = tmp_path / "trusted.txt"
    trusted.write_text(pub + "\n")
    with pytest.raises(SystemExit):
        receipts.main(["quorum", str(forged), "--trusted", str(trusted), "--min", "0"])


def test_verify_and_quorum_fail_closed_on_a_missing_file(tmp_path, monkeypatch, capsys) -> None:
    from cortensor_validator import receipts

    key, pub = _make_validator(tmp_path, "honest")
    good, _, _ = _batch_receipts(tmp_path, monkeypatch, "val-a", key=key)
    trusted = tmp_path / "trusted.txt"
    trusted.write_text(pub + "\n")
    missing = tmp_path / "missing.jsonl"
    no_keys = tmp_path / "no_keys.txt"
    capsys.readouterr()
    cases = [
        ["verify", str(missing), "--trusted", str(trusted)],
        ["verify", str(good), "--trusted", str(no_keys)],
        ["quorum", str(good), str(missing), "--trusted", str(trusted), "--min", "1"],
        ["quorum", str(good), "--trusted", str(no_keys), "--min", "1"],
    ]
    for argv in cases:
        assert receipts.main(argv) == 1
        err = capsys.readouterr().err.strip()
        assert err.startswith("cannot read ") and err.endswith("nothing verified")
        assert "Traceback" not in err and len(err.splitlines()) == 1


def test_batch_fails_closed_on_a_missing_input_or_unwritable_output(tmp_path, capsys) -> None:
    from cortensor_validator import receipts

    key, _ = _make_validator(tmp_path, "honest")
    tasks = Path(__file__).resolve().parents[1] / "examples" / "tasks.jsonl"
    out = tmp_path / "out.jsonl"
    capsys.readouterr()
    cases = [
        ["batch", str(tmp_path / "missing.jsonl"), "--out", str(out), "--key", str(key)],
        ["batch", str(tasks), "--out", str(out), "--key", str(tmp_path / "missing.key")],
        ["batch", str(tasks), "--out", str(tmp_path / "no_dir" / "out.jsonl"), "--key", str(key)],
    ]
    for argv in cases:
        assert receipts.main(argv) == 1
        err = capsys.readouterr().err.strip()
        assert err.startswith("cannot use ") and err.endswith("no receipts written")
        assert len(err.splitlines()) == 1
    assert not out.exists()


@pytest.mark.parametrize(
    ("tasks_text", "key_text", "reason"),
    [
        ('{"task_id": "t1", "code": \n', None, "line 1 is not JSON"),
        ('{"task_id": "t1", "input": 1, "expected": 1}\n', None, "line 1 is missing code"),
        ('{"task_id": "t1", "code": "x", "input": 1, "expected": 1}\n', "not hex\n", "is not an ed25519 private key"),
        ('{"task_id": ["t1"], "code": "x", "input": 1, "expected": 1}\n', None, "line 1 has a non-string task_id"),
        ('{"task_id": "t1", "code": 5, "input": 1, "expected": 1}\n', None, "line 1 has a non-string code"),
        (b'{"task_id": "t\xff"}\n', None, "is not UTF-8 text"),
        ('{"task_id": "\\ud800", "code": "x", "input": 1, "expected": 1}\n', None, "cannot be encoded as UTF-8"),
        ("[" * 100000 + "\n", None, "nested too deeply"),
    ],
)
def test_batch_fails_closed_on_malformed_tasks_or_key(tmp_path, capsys, tasks_text, key_text, reason) -> None:
    from cortensor_validator import receipts

    key, _ = _make_validator(tmp_path, "honest")
    if key_text is not None:
        key.write_text(key_text)
    tasks = tmp_path / "tasks.jsonl"
    if isinstance(tasks_text, bytes):
        tasks.write_bytes(tasks_text)
    else:
        tasks.write_text(tasks_text)
    out = tmp_path / "out.jsonl"
    capsys.readouterr()
    assert receipts.main(["batch", str(tasks), "--out", str(out), "--key", str(key)]) == 1
    captured = capsys.readouterr()
    err = captured.err.strip()
    assert reason in err and err.endswith("no receipts written") and len(err.splitlines()) == 1
    assert captured.out == "" and not out.exists()


def test_ablation_table_is_current_for_the_code_tests_and_samples() -> None:
    import importlib.util
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location("ablate", root / "scripts" / "ablate_receipt_checks.py")
    ablate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ablate)
    recorded = json.loads((root / "docs" / "receipt_ablation.json").read_text())["inputs"]
    current = ablate.input_hashes(root)
    stale = sorted(name for name in recorded.keys() | current.keys() if recorded.get(name) != current.get(name))
    # A docs edit never shows up here. A change to the code, tests or samples does: rerun the ablation.
    assert not stale, f"rerun scripts/ablate_receipt_checks.py, these inputs changed: {stale}"

