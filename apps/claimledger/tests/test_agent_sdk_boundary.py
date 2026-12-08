"""Tests for ClaimLedger's real OpenMinion SDK tool and approval boundary."""

import json
from types import SimpleNamespace

import pytest
from openminion import APIRuntime

import claim_ledger.agent as agent_module
from claim_ledger.models import AtomicClaim
from claim_ledger.persistence import load_audit
from claim_ledger.tools import persist_audit
from tests.sdk_agent_fixture import provider  # noqa: F401
from tests.sdk_boundary_support import Provider, _audit


@pytest.mark.allow_loopback
def test_real_sdk_approval_rejects_altered_persist_arguments(tmp_path, monkeypatch, provider):
    audit = _audit()
    output = tmp_path / "denied.json"
    expected = audit.model_dump(mode="json")
    altered = {**expected, "audit_id": "unauthorized-audit"}
    loopback = provider(Provider("persist_audit", {
        "audit": altered,
        "output_path": str(output.resolve()),
        "approved": True,
    }, always_deny=True))
    config_path = loopback.config_path
    with agent_module.Agent(
        instructions=agent_module.PERSIST_INSTRUCTIONS,
        tools=[persist_audit],
        forced_tools=["persist_audit"],
        session_id="session-sdk-denied-persistence",
        config_path=config_path,
        agent_id=None,
        model=None,
    ) as agent:
        result = agent.run(
            "tool persist_audit " + json.dumps({
                "audit": altered,
                "output_path": str(output.resolve()),
                "approved": True,
            }),
            timeout_seconds=30,
            approval_callback=lambda tool_name, args, _approval_id: (
                tool_name == "persist_audit"
                and args == {
                    "audit": expected,
                    "output_path": str(output.resolve()),
                    "approved": True,
                }
            ),
        )
    assert "Confirmation denied" in result.text
    assert loopback.tool_calls == 1
    assert not output.exists()


@pytest.mark.allow_loopback
def test_real_sdk_closure_failure_after_tool_write_returns_verified_artifact(tmp_path, provider):
    audit = _audit()
    output = tmp_path / "closure-written.json"
    loopback = provider(Provider("persist_audit", {
        "audit": audit.model_dump(mode="json"),
        "output_path": str(output.resolve()),
        "approved": True,
    }, closure_failure_sessions={"session-sdk-closure-persistence"},
       remove_artifact_on_closure_failure=False))
    result = agent_module.persist_audit_live(
        audit, str(output), "session-sdk-closure", config_path=loopback.config_path,
        timeout_seconds=30, max_attempts=2,
    )

    assert result == {"output_path": str(output.resolve()), "audit_id": audit.audit_id, "written": True}
    assert load_audit(output) == audit
    assert loopback.tool_calls == 1
    assert loopback.tool_sessions == ["session-sdk-closure-persistence"]
    assert loopback.closed == 1
    assert loopback.judge_sessions == ["session-sdk-closure-persistence"]
    assert json.loads(output.read_text(encoding="utf-8")) == audit.model_dump(mode="json")


@pytest.mark.allow_loopback
def test_real_sdk_exhausted_closure_retries_do_not_fake_success(tmp_path, monkeypatch, provider):
    audit = _audit()
    output = tmp_path / "missing.json"
    sessions = {"session-sdk-missing-persistence", "session-sdk-missing-persistence-retry-2"}
    import claim_ledger.tools as tools_module

    # Simulate a successful tool response whose filesystem sink produces no artifact.
    monkeypatch.setattr(tools_module, "atomic_write_json", lambda _path, _artifact: None)
    loopback = provider(Provider("persist_audit", {
        "audit": audit.model_dump(mode="json"),
        "output_path": str(output.resolve()),
        "approved": True,
    }, closure_failure_sessions=sessions))
    with pytest.raises(RuntimeError, match="closure judgment remained unavailable"):
        agent_module.persist_audit_live(
            audit, str(output), "session-sdk-missing", config_path=loopback.config_path,
            timeout_seconds=30, max_attempts=2,
        )

    assert loopback.sent is True
    assert loopback.tool_calls == 2
    assert loopback.tool_sessions == [
        "session-sdk-missing-persistence", "session-sdk-missing-persistence-retry-2",
    ]
    assert loopback.judge_sessions == loopback.tool_sessions
    assert loopback.closed == 2
    assert loopback.errors == []
    assert not output.exists()


@pytest.mark.allow_loopback
def test_real_sdk_closure_failure_without_artifact_retries_with_fresh_session(tmp_path, provider):
    audit = _audit()
    output = tmp_path / "retry-written.json"
    loopback = provider(Provider("persist_audit", {
        "audit": audit.model_dump(mode="json"),
        "output_path": str(output.resolve()),
        "approved": True,
    }, closure_failure_sessions={"session-sdk-retry-persistence"}))
    attempts = []
    original_factory = agent_module.Agent

    def recording_factory(**kwargs):
        attempts.append(kwargs["session_id"])
        return original_factory(**kwargs)

    agent_module.Agent = recording_factory
    try:
        result = agent_module.persist_audit_live(
            audit, str(output), "session-sdk-retry", config_path=loopback.config_path,
            timeout_seconds=30, max_attempts=2,
        )
    finally:
        agent_module.Agent = original_factory

    assert attempts == [
        "session-sdk-retry-persistence", "session-sdk-retry-persistence-retry-2",
    ]

    assert result == {
        "output_path": str(output.resolve()), "audit_id": audit.audit_id, "written": True,
    }
    assert load_audit(output) == audit
    assert loopback.tool_sessions == [
        "session-sdk-retry-persistence", "session-sdk-retry-persistence-retry-2",
    ]
    assert loopback.tool_calls == 2
    assert loopback.closed == 2
    assert loopback.judge_sessions == loopback.tool_sessions
    assert json.loads(output.read_text(encoding="utf-8")) == audit.model_dump(mode="json")


@pytest.mark.allow_loopback
def test_real_sdk_non_closure_failure_propagates_without_retry(tmp_path, provider):
    audit = _audit()
    output = tmp_path / "not-written.json"
    loopback = provider(Provider("persist_audit", {
        "audit": audit.model_dump(mode="json"),
        "output_path": str(output.resolve()),
        "approved": True,
    }, deny_tool=True))
    with pytest.raises(Exception) as raised:
        agent_module.persist_audit_live(
            audit, str(output), "session-sdk-provider-error", config_path=loopback.config_path,
            timeout_seconds=30, max_attempts=2,
        )

    assert "closure judgment" not in str(raised.value)
    assert loopback.tool_sessions == ["session-sdk-provider-error-persistence"]
    assert loopback.closed == 0
    assert not output.exists()


@pytest.mark.allow_loopback
def test_real_sdk_mismatched_artifact_is_never_reported_as_written(tmp_path, monkeypatch, provider):
    import claim_ledger.tools as tools_module

    audit = _audit()
    output = tmp_path / "mismatched.json"
    payload = audit.model_dump(mode="json")
    payload["audit_id"] = "not-the-approved-audit"

    loopback = provider(Provider("persist_audit", {
        "audit": audit.model_dump(mode="json"),
        "output_path": str(output.resolve()),
        "approved": True,
    }))

    original_write = tools_module.atomic_write_json
    writes = []

    def recording_write(path, artifact):
        assert artifact == audit.model_dump(mode="json")
        writes.append(artifact)
        original_write(path, payload)
        return None

    monkeypatch.setattr(tools_module, "atomic_write_json", recording_write)
    try:
        with pytest.raises(RuntimeError, match="did not produce a matching artifact"):
            agent_module.persist_audit_live(
                audit, str(output), "session-sdk-mismatch", config_path=loopback.config_path,
                timeout_seconds=30, max_attempts=1,
            )
    finally:
        monkeypatch.setattr(tools_module, "atomic_write_json", original_write)

    assert writes == [audit.model_dump(mode="json")]
    assert output.exists()
    assert json.loads(output.read_text(encoding="utf-8"))["audit_id"] == "not-the-approved-audit"


def test_live_extraction_configures_typed_agent_tools_session_and_denial(monkeypatch):
    calls = {}

    class FakeAgent:
        def __init__(self, **kwargs):
            calls["init"] = kwargs

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            calls["closed"] = True

        def run(self, prompt, **kwargs):
            calls["prompt"] = prompt
            calls["run"] = kwargs
            return SimpleNamespace(
                output=AtomicClaim(claim_id="C001", text="The trial enrolled 180 participants."),
                session_id="session-live-1",
            )

    monkeypatch.setattr(agent_module, "Agent", FakeAgent)
    claim, session_id = agent_module.extract_claim_live(
        "The trial enrolled 180 participants.",
        [{"source_id": "SRC1", "sentences": [{"evidence_id": "SRC1:S001", "text": "Evidence."}]}],
        "session-live-1", config_path="operator.json", agent_id="local-model",
    )
    assert claim.text == "The trial enrolled 180 participants."
    assert session_id == "session-live-1"
    assert calls["init"]["output_type"] is AtomicClaim
    assert calls["init"]["session_id"] == "session-live-1"
    assert calls["init"]["config_path"] == "operator.json"
    assert calls["init"]["agent_id"] == "local-model"
    assert calls["init"]["tools"][0].tool_decl.name == "split_claim_text"
    assert calls["init"]["forced_tools"] == ["split_claim_text"]
    assert calls["run"]["approval_callback"]("persist_audit", {"approved": True}, "id") is False
    assert calls["closed"] is True


def test_decorated_tool_risk_metadata():
    from claim_ledger.tools import persist_audit, read_local_sources, score_claim_evidence

    assert read_local_sources.tool_decl.min_scope == "READ_ONLY"
    assert read_local_sources.tool_decl.idempotent is True
    assert score_claim_evidence.tool_decl.min_scope == "READ_ONLY"
    assert score_claim_evidence.tool_decl.idempotent is True
    assert persist_audit.tool_decl.min_scope != "READ_ONLY"


@pytest.mark.allow_loopback
def test_real_sdk_persistence_calls_tool_approves_and_writes_artifact(tmp_path, provider):
    audit = _audit()
    output = tmp_path / "audit.json"
    expected = audit.model_dump(mode="json")
    loopback = provider(Provider("persist_audit", {
        "audit": expected,
        "output_path": str(output.resolve()),
        "approved": True,
    }))
    result = agent_module.persist_audit_live(
        audit, str(output), "session-sdk-persistence", config_path=loopback.config_path,
        timeout_seconds=30,
    )

    assert result == {"output_path": str(output.resolve()), "audit_id": audit.audit_id, "written": True}
    assert load_audit(output) == audit
    assert "persist_audit" in loopback.seen_tools
    assert loopback.sent is True
    assert loopback.tool_sessions == ["session-sdk-persistence-persistence"]
