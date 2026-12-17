from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from openminion.api import (
    ToolCallSummary,
    TurnChunk,
    TurnResponse,
    TurnTelemetry,
)
from openminion.base.config import OpenMinionConfig
from openminion.modules.policy.runtime.action_policy import build_action_policy_service
from openminion.modules.tool.registry import ToolRegistry

from minion_sentinel.runtime_runner import AuditOptions, run_audit


FIXTURE_REPO = Path(__file__).resolve().parents[1] / "fixtures" / "sample_hackathon_repo"


class _FakeTurnHandle:
    def __init__(self, summary_text: str) -> None:
        self._summary_text = summary_text
        self.resolved_approvals: list[tuple[str, str]] = []

    def stream(self, timeout_s: float | None = None):
        del timeout_s
        yield TurnChunk(trace_id="trace-stream-1", kind="status", sequence=1, data={"phase": "started"})
        yield TurnChunk(
            trace_id="trace-stream-1",
            kind="final_text",
            sequence=2,
            data={"text": self._summary_text},
        )
        yield TurnChunk(trace_id="trace-stream-1", kind="status", sequence=3, data={"phase": "completed"})

    def resolve_approval(self, *, approval_id: str, decision: str) -> bool:
        self.resolved_approvals.append((approval_id, decision))
        return True

    def result(self, timeout_s: float | None = None) -> TurnResponse:
        del timeout_s
        return TurnResponse(
            final_text=self._summary_text,
            tool_calls_summary=[
                ToolCallSummary(name="scan_secrets", count=1, status="ok", duration_ms=4)
            ],
            telemetry=TurnTelemetry(tokens_in=120, tokens_out=45, duration_ms=210, retries=0),
            errors=[],
        )


class _ScriptedOpenMinionRuntime:
    """In-memory runtime exercising real ToolRegistry, PolicyCtl, Agent, subagent, and TurnChunks."""

    def __init__(self, tmp_path: Path) -> None:
        self.tools = ToolRegistry()
        self.action_policy = build_action_policy_service(
            config=OpenMinionConfig(),
            tool_registry=self.tools,
            data_root=tmp_path / "policy_data",
        )
        self.turns: list[dict[str, Any]] = []
        self.subagent_contexts: list[Any] = []
        self.closed = False

    def runtime_posture(self, *, agent_id: str | None = None) -> dict[str, Any]:
        del agent_id
        return {"provider": "scripted-test", "permission_mode": "ask"}

    def tool_inventory_report(self, *, readiness: bool = False) -> list[dict[str, Any]]:
        del readiness
        return [{"name": name} for name in self.tools.list()]

    def submit_turn(self, *, payload: dict[str, object]) -> _FakeTurnHandle:
        return _FakeTurnHandle(f"Streamed summary for session {payload.get('session_id')}")

    def run_turn(
        self,
        *,
        payload: dict[str, Any],
        progress_callback: Any = None,
        approval_callback: Any = None,
        cancel_event: Any = None,
        trusted_subagent_context: Any = None,
    ) -> dict[str, Any]:
        del progress_callback, cancel_event
        self.turns.append(dict(payload))
        if trusted_subagent_context is not None:
            self.subagent_contexts.append(trusted_subagent_context)
            return {
                "body": json.dumps(
                    {
                        "verified": True,
                        "checked_claims": ["scan_secrets", "check_openminion_compliance"],
                        "gaps": [],
                        "notes": "Verified against actual repo files.",
                    }
                ),
                "id": "res-verifier-1",
                "run_id": trusted_subagent_context.child_run_id,
                "run_state": "completed",
                "session_id": payload["session_id"],
                "metadata": {"trace_id": "trace-sub-1", "thread_id": "thread-sub-1"},
                "stats": {"tokens_in": 50, "tokens_out": 20},
            }

        forced = payload.get("forced_tools") or []
        if "write_audit_report" in forced:
            repo_val = payload["message"].split("Write RELEASE_AUDIT.md inside ", 1)[1].rstrip(".")
            req = {
                "repo_path": repo_val,
                "filename": "RELEASE_AUDIT.md",
            }
            tool_spec = self.tools.get("write_audit_report")
            decision = self.action_policy.check(
                {"tool": "write_audit_report", "method": "default", "args": req}, {}
            )
            assert decision.decision == "REQUIRE_CONFIRM"
            if approval_callback is None:
                return {
                    "body": "Policy confirmation required before writing RELEASE_AUDIT.md.",
                    "id": "res-pause-1",
                    "run_id": "run-write-pause",
                    "run_state": "paused",
                    "session_id": payload["session_id"],
                    "metadata": {
                        "trace_id": "trace-write-1",
                        "thread_id": "thread-write-1",
                        "respond_kind": "policy_confirmation_prompt",
                        "approval_id": "ap-write-1",
                    },
                    "stats": {},
                }
            approved = approval_callback("write_audit_report", req, "ap-write-1", {})
            if not approved:
                return {
                    "body": "Confirmation denied. The action was not run.",
                    "id": "res-deny-1",
                    "run_id": "run-write-deny",
                    "run_state": "completed",
                    "session_id": payload["session_id"],
                    "metadata": {"trace_id": "trace-write-2", "thread_id": "thread-write-2"},
                    "stats": {},
                }
            out = tool_spec.handler(req, None)
            return {
                "body": f"Wrote audit report to {out['path']}",
                "id": "res-write-ok",
                "run_id": "run-write-ok",
                "run_state": "completed",
                "session_id": payload["session_id"],
                "metadata": {"trace_id": "trace-write-3", "thread_id": "thread-write-3"},
                "stats": {},
            }

        # Coordinator turn: execute real read-only tools via ToolRegistry
        msg = payload["message"]
        repo_path = msg.split("Audit repository ", 1)[1].split(" against base_ref ", 1)[0].strip()
        scan = self.tools.get("run_full_audit_scan").handler({"repo_path": repo_path}, None)
        secrets = scan["secrets"]
        sdk = scan["sdk_compliance"]
        tests = scan["tests"]

        findings = []
        if secrets["secret_hits"] > 0:
            hit = secrets["findings"][0]
            findings.append(
                {
                    "category": "security",
                    "severity": "critical",
                    "file_path": hit["file_path"],
                    "summary": f"{hit['pattern']} detected ({hit['redacted_match']}).",
                    "recommendation": "Remove hardcoded credential and use environment variables.",
                }
            )
        for imp in sdk["internal_or_unsupported_imports"]:
            findings.append(
                {
                    "category": "sdk_compliance",
                    "severity": "medium",
                    "file_path": imp["file_path"],
                    "summary": f"Internal import: {imp['module']}",
                    "recommendation": "Import from openminion or openminion.api.",
                }
            )

        verdict = "BLOCK" if secrets["secret_hits"] > 0 else "PASS"
        report_payload = {
            "repo_name": Path(repo_path).name,
            "verdict": verdict,
            "summary": f"Found {len(findings)} issue(s); tests passed={tests['passed']}.",
            "findings": findings,
            "checks_passed": ["pytest smoke"] if tests["passed"] else [],
            "checks_failed": ["secret hygiene"] if secrets["secret_hits"] > 0 else [],
            "recommended_next_steps": ["Rotate placeholder secret and fix internal SDK import."],
        }
        return {
            "body": json.dumps(report_payload),
            "id": "res-coord-1",
            "run_id": "run-coord-1",
            "run_state": "completed",
            "session_id": payload["session_id"],
            "metadata": {
                "trace_id": "trace-coord-1",
                "thread_id": "thread-coord-1",
                "provider": "scripted-test",
            },
            "stats": {"tokens_in": 100, "tokens_out": 50},
        }

    def close(self) -> None:
        self.closed = True
        self.action_policy.close()


def test_full_sentinel_workflow_approval_deny_then_allow_and_resume(tmp_path: Path) -> None:
    target = tmp_path / "sample_repo"
    shutil.copytree(FIXTURE_REPO, target)
    state_dir = tmp_path / "state"
    runtime = _ScriptedOpenMinionRuntime(tmp_path)

    try:
        # Run 1: deny write -> RELEASE_AUDIT.md must NOT be written
        deny_bundle = run_audit(
            AuditOptions(
                repo_path=target,
                session_id="sess-e2e",
                write_report=True,
                approval_mode="deny",
                state_dir=state_dir,
            ),
            runtime=runtime,  # type: ignore[arg-type]
        )
        assert deny_bundle.report.verdict == "BLOCK"
        assert not (target / "RELEASE_AUDIT.md").exists()
        assert deny_bundle.diagnostics.approval_events == [
            {"approval_id": "ap-write-1", "tool": "write_audit_report", "decision": "deny"}
        ]
        assert deny_bundle.diagnostics.subagent_verification is not None
        assert deny_bundle.diagnostics.subagent_verification.verified is True
        assert deny_bundle.diagnostics.stream_chunk_counts == {"status": 2, "final_text": 1}
        assert deny_bundle.diagnostics_path is not None and deny_bundle.diagnostics_path.exists()

        # Verify bounded subagent isolation contract
        assert len(runtime.subagent_contexts) == 1
        ctx = runtime.subagent_contexts[0]
        assert ctx.parent_transcript_inherited is False
        assert ctx.implicit_memory_write is False
        assert "write_audit_report" not in ctx.tool_allowlist

        # Run 2: resume same session + allow_once -> writes RELEASE_AUDIT.md and recalls MemoryBundle
        allow_bundle = run_audit(
            AuditOptions(
                repo_path=target,
                session_id="sess-e2e",
                resume=True,
                write_report=True,
                approval_mode="allow_once",
                state_dir=state_dir,
            ),
            runtime=runtime,  # type: ignore[arg-type]
        )
        assert (target / "RELEASE_AUDIT.md").exists()
        assert "BLOCK" in (target / "RELEASE_AUDIT.md").read_text(encoding="utf-8")
        assert allow_bundle.diagnostics.approval_events == [
            {"approval_id": "ap-write-1", "tool": "write_audit_report", "decision": "allow_once"}
        ]
        coord_turn_2 = [
            t
            for t in runtime.turns
            if "Prior audit on" in str(t.get("override_system_prompt", ""))
        ]
        assert len(coord_turn_2) == 1
        assert coord_turn_2[0]["inbound_metadata"].get("resume") == "true"

        # Run 3: pause mode without callback records policy_confirmation_prompt pause
        pause_bundle = run_audit(
            AuditOptions(
                repo_path=target,
                session_id="sess-pause",
                write_report=True,
                approval_mode="pause",
                verify_with_subagent=False,
                state_dir=state_dir,
            ),
            runtime=runtime,  # type: ignore[arg-type]
        )
        assert pause_bundle.diagnostics.approval_events == [
            {
                "approval_id": "ap-write-1",
                "tool": "write_audit_report",
                "decision": "paused_for_operator",
            }
        ]
    finally:
        runtime.close()
