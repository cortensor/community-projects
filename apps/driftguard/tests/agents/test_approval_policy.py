"""Tests for OpenMinion action policy approval callbacks and interactive thread resume."""

from dataclasses import dataclass, field
from typing import Any

from driftguard.agents.approval_policy import ApprovalAuditLog, build_approval_callback
from driftguard.agents.session_runner import run_with_interactive_approval


@dataclass
class _FakeAgentResult:
    text: str
    thread_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    stats: dict[str, Any] = field(default_factory=dict)


class _PauseResumeFakeAgent:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str | None, bool]] = []

    def run_stream(self, message: str, *, session_id=None, thread_id=None, on_delta=None, approval_callback=None, resume=False, **_) -> _FakeAgentResult:
        del session_id, approval_callback
        if on_delta:
            on_delta({"kind": "policy_pause"})
        self.calls.append((message, thread_id, resume))
        return _FakeAgentResult(
            text="Confirm running write_patch_bundle?",
            thread_id="thr-42",
            metadata={"respond_kind": "policy_confirmation_prompt"},
        )

    def run(self, message: str, *, thread_id=None, **_) -> _FakeAgentResult:
        self.calls.append((message, thread_id, False))
        if thread_id is None:
            return _FakeAgentResult(
                text="Confirm running write_patch_bundle?",
                thread_id="thr-42",
                metadata={"respond_kind": "policy_confirmation_prompt"},
            )
        return _FakeAgentResult(text=f"resumed:{message}", thread_id=thread_id)


def test_pause_deny_and_resume_thread() -> None:
    log = ApprovalAuditLog()
    assert build_approval_callback("pause", {"write_patch_bundle"}, log) is None

    deny_cb = build_approval_callback("deny", {"write_patch_bundle"}, log)
    assert deny_cb is not None
    assert deny_cb("write_patch_bundle", {}, "ap-1") is False

    once_cb = build_approval_callback("allow_once", {"write_patch_bundle"}, log)
    assert once_cb is not None
    assert once_cb("other_tool", {}, "ap-2") is False
    assert once_cb("write_patch_bundle", {}, "ap-3") is True
    assert once_cb("write_patch_bundle", {}, "ap-4") is False

    fake_agent = _PauseResumeFakeAgent()
    deltas: list[object] = []
    resumed_yes = run_with_interactive_approval(
        fake_agent,
        "audit repo",
        session_id="s-1",
        on_delta=deltas.append,
        confirm_fn=lambda _: True,
    )
    assert resumed_yes.text == "resumed:yes"
    assert fake_agent.calls[-1] == ("yes", "thr-42", False)
    assert len(deltas) == 1

    resumed_no = run_with_interactive_approval(fake_agent, "audit repo", confirm_fn=lambda _: False)
    assert resumed_no.text == "resumed:no"
