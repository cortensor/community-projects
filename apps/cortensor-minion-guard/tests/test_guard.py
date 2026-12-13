"""Tests for Cortensor Minion Guard tools, ActionPolicy scoping, and Agent orchestration."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from openminion.modules.policy.runtime.action_policy import derive_tool_risk_spec
from openminion.modules.tool.registry import ToolRegistry

from cortensor_minion_guard.agent import (
    PreflightVerdict,
    build_approval_callback,
    run_preflight,
)
from cortensor_minion_guard.tools import (
    inspect_git_workspace,
    probe_inference_endpoint,
    scan_working_tree_secrets,
    write_preflight_report,
)


def _init_git_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "sample-repo"
    repo.mkdir()
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
    (repo / "README.md").write_text("# demo\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)
    return repo


def test_tool_risk_classification_separates_reads_from_guarded_writes() -> None:
    read_spec = derive_tool_risk_spec(
        tool_name="inspect_git_workspace", tool=inspect_git_workspace.tool_decl
    )
    write_spec = derive_tool_risk_spec(
        tool_name="write_preflight_report", tool=write_preflight_report.tool_decl
    )
    assert read_spec.risk_class == "read"
    assert read_spec.default_confirm is False
    assert write_spec.risk_class == "write"
    assert write_spec.default_confirm is True


def test_inspect_git_workspace_and_secret_scan(tmp_path: Path) -> None:
    repo = _init_git_repo(tmp_path)
    (repo / "README.md").write_text("API_KEY=ghp_1234567890abcdefghijklmno\n", encoding="utf-8")

    ws = json.loads(inspect_git_workspace(str(repo)))
    assert ws["ok"] is True
    assert ws["dirty_count"] == 1

    scan = json.loads(scan_working_tree_secrets(str(repo)))
    assert scan["ok"] is True
    assert scan["findings_count"] == 1
    assert scan["findings"][0]["pattern"] == "github_token"


def test_probe_inference_endpoint_rejects_non_http_url() -> None:
    res = json.loads(probe_inference_endpoint("file:///etc/passwd"))
    assert res["ok"] is False
    assert "Invalid HTTP(S) URL" in res["error"]


def test_write_preflight_report_confines_to_guard_subdir(tmp_path: Path) -> None:
    res = json.loads(
        write_preflight_report(
            str(tmp_path),
            "# Report\nAll clear.",
            filename="../../escape.md",
        )
    )
    assert res["ok"] is True
    written = Path(res["written_path"])
    assert written.parent == tmp_path.resolve() / ".cortensor-guard"
    assert written.name == "escape.md"


def test_approval_callback_only_allows_write_preflight_report_when_enabled() -> None:
    deny_cb = build_approval_callback(allow_report_write=False)
    allow_cb = build_approval_callback(allow_report_write=True)
    assert deny_cb("write_preflight_report", {}, "a1") is False
    assert allow_cb("write_preflight_report", {}, "a1") is True
    assert allow_cb("other_tool", {}, "a2") is False


def test_run_preflight_returns_validated_verdict_with_fake_runtime(tmp_path: Path) -> None:
    repo = _init_git_repo(tmp_path)

    class _FakeRuntime:
        def __init__(self) -> None:
            self.tools = ToolRegistry()
            self.invoked_tools: list[str] = []

        def run_turn(self, *, payload: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
            for tool_name in payload.get("allowed_tools", ()):
                if tool_name in self.tools.list():
                    self.invoked_tools.append(tool_name)
                    if tool_name == "inspect_git_workspace":
                        self.tools.get(tool_name).handler({"repo_path": str(repo)}, None)
            verdict = PreflightVerdict(
                verdict="READY",
                risk_level="low",
                summary="Clean working tree and reachable endpoint.",
            )
            return {
                "body": verdict.model_dump_json(),
                "id": "res-1",
                "run_id": "run-1",
                "run_state": "COMPLETED",
                "session_id": payload.get("session_id"),
                "metadata": {"thread_id": "thr-1"},
                "stats": {"tokens_in": 10, "tokens_out": 20},
            }

        def close(self) -> None:
            return None

    fake = _FakeRuntime()
    result = run_preflight(repo_path=str(repo), runtime=fake, save_report=False)
    assert result.output.verdict == "READY"
    assert "inspect_git_workspace" in fake.invoked_tools
    assert "write_preflight_report" not in fake.invoked_tools
    assert result.thread_id == "thr-1"


def test_run_preflight_falls_back_to_stage2_formatter_and_retries_invalid_json(
    tmp_path: Path,
) -> None:
    repo = _init_git_repo(tmp_path)

    class _TwoStageRuntime:
        def __init__(self) -> None:
            self.tools = ToolRegistry()
            self.calls: list[dict[str, Any]] = []

        def run_turn(self, *, payload: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
            self.calls.append(payload)
            turn_index = len(self.calls)
            if turn_index == 1:
                body = "Prose summary: repo clean, endpoint 200 OK."
            elif turn_index == 2:
                body = '{"verdict": "INVALID"}'
            else:
                body = PreflightVerdict(
                    verdict="READY",
                    risk_level="low",
                    summary="Recovered via bounded validation retry.",
                ).model_dump_json()
            return {
                "body": body,
                "id": f"res-{turn_index}",
                "run_id": f"run-{turn_index}",
                "run_state": "COMPLETED",
                "session_id": payload.get("session_id"),
                "metadata": {"thread_id": f"thr-{turn_index}"},
                "stats": {"tokens_in": 10, "tokens_out": 20},
            }

        def close(self) -> None:
            return None

    fake = _TwoStageRuntime()
    result = run_preflight(repo_path=str(repo), runtime=fake, session_id="demo")
    assert len(fake.calls) == 3
    assert fake.calls[1]["session_id"] == "demo-format"
    assert result.output.verdict == "READY"
    assert "Recovered" in result.output.summary
