from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from reprominion.models import (
    Criterion,
    IssueRef,
    ReproPlan,
    RunResult,
    Verdict,
)
from reprominion.sandbox import Sandbox, SandboxError
from reprominion.workflow import (
    PlanDraftError,
    ReproWorkflow,
    is_rate_limit_error,
    recover_plan_from_text,
)


def make_issue(number: int = 1219) -> dict:
    return {
        "repo": "openminion/openminion",
        "number": number,
        "title": "Fake issue for workflow tests",
        "state": "open",
        "url": f"https://github.com/openminion/openminion/issues/{number}",
        "author": "tester",
        "labels": ["bug"],
        "created_at": "2026-01-01T00:00:00Z",
        "body": "Steps to reproduce the fake bug.",
        "body_truncated": False,
    }


def make_plan(script: str, **overrides) -> ReproPlan:
    data = {
        "issue_number": 1219,
        "title": "fake",
        "bug_summary": "the fake bug",
        "package": "openminion",
        "version": "0.1.27",
        "script": script,
        "expectation": "the fake expected behaviour",
        "criteria": [Criterion(kind="exit_nonzero")],
        "hypothesis": "a failing assertion is a reproduced bug",
    }
    data.update(overrides)
    return ReproPlan(**data)


def make_sandbox(tmp_path: Path) -> Sandbox:
    return Sandbox(
        tmp_path / "out" / "_sandboxes",
        tmp_path / "out" / "_envs",
        python_override=sys.executable,
    )


def make_workflow(tmp_path: Path, planner, **overrides) -> ReproWorkflow:
    kwargs = {
        "max_attempts": 2,
        "timeout_s": 10.0,
        "use_agents": False,
        "planner": planner,
        "sandbox": make_sandbox(tmp_path),
        "issue": make_issue(),
        "out_root": tmp_path / "out",
        "enable_memory": False,
        "enable_verifier": False,
    }
    kwargs.update(overrides)
    ref = IssueRef(
        repo="openminion/openminion",
        number=1219,
        url="https://github.com/openminion/openminion/issues/1219",
    )
    return ReproWorkflow(tmp_path, ref, **kwargs)


FAIL_SCRIPT = "print('checking')\nassert 1 == 2, 'fake bug reproduced'\n"
PASS_SCRIPT = "print('OK: bug not reproduced')\nassert 1 == 1\n"


def test_reproduced_flow_writes_artifacts(tmp_path):
    prompts = []

    def planner(prompt, previous):
        prompts.append(prompt)
        return make_plan(FAIL_SCRIPT)

    wf = make_workflow(tmp_path, planner)
    report = wf.run()

    assert report.verdict == Verdict.REPRODUCED
    assert report.attempts == 1
    assert report.exit_code == 1
    assert report.criterion_results[0].passed is True
    assert report.package == "openminion" and report.version == "0.1.27"
    assert report.timing["total_s"] >= 0
    assert len(prompts) == 1
    assert "Fake issue for workflow tests" in prompts[0]
    assert "openminion==0.1.27" in prompts[0]

    out_dir = tmp_path / "out" / "1219"
    for name in ("repro.py", "REPORT.md", "verdict.json", "run.log", "issue.json"):
        assert (out_dir / name).exists(), name
    assert (out_dir / "repro.py").read_text(encoding="utf-8") == FAIL_SCRIPT
    payload = json.loads((out_dir / "verdict.json").read_text(encoding="utf-8"))
    assert payload["verdict"] == "REPRODUCED"
    assert payload["exit_code"] == 1
    assert payload["attempts"] == 1
    report_text = (out_dir / "REPORT.md").read_text(encoding="utf-8")
    assert "## Verdict: **REPRODUCED**" in report_text
    assert "assert 1 == 2" in report_text
    assert "fake bug reproduced" in report_text
    assert list((out_dir / "attempts").glob("attempt-*.json"))
    assert (out_dir / "attempt-1.run.log").exists()
    log_text = (out_dir / "run.log").read_text(encoding="utf-8")
    assert "attempt 1: verdict=REPRODUCED" in log_text


def test_retry_with_logs_uses_same_planner_and_previous_script(tmp_path):
    prompts = []
    plans = [make_plan(PASS_SCRIPT), make_plan(FAIL_SCRIPT)]

    def planner(prompt, previous):
        prompts.append(prompt)
        return plans[len(prompts) - 1]

    wf = make_workflow(tmp_path, planner, max_attempts=2)
    report = wf.run()

    assert report.verdict == Verdict.REPRODUCED
    assert report.attempts == 2
    assert len(prompts) == 2
    assert "Previous attempt" in prompts[1]
    assert "NOT_REPRODUCED" in prompts[1]
    assert "assert 1 == 1" in prompts[1]  # previous script is shown to the model
    assert "OK: bug not reproduced" in prompts[1]  # previous run log is shown
    assert [d["verdict"] for d in report.attempts_detail] == [
        "NOT_REPRODUCED",
        "REPRODUCED",
    ]
    assert len(list((tmp_path / "out" / "1219" / "attempts").glob("attempt-*.json"))) == 2


def test_exhausted_attempts_returns_not_reproduced(tmp_path):
    def planner(prompt, previous):
        return make_plan(PASS_SCRIPT)

    wf = make_workflow(tmp_path, planner, max_attempts=3)
    report = wf.run()
    assert report.verdict == Verdict.NOT_REPRODUCED
    assert report.attempts == 3
    assert report.exit_code == 0


def test_guard_violation_is_inconclusive_without_execution(tmp_path):
    def planner(prompt, previous):
        return make_plan("import subprocess\nsubprocess.run(['true'])\nassert 1 == 2\n")

    wf = make_workflow(tmp_path, planner, max_attempts=1)
    report = wf.run()
    assert report.verdict == Verdict.INCONCLUSIVE
    assert report.exit_code is None
    assert "static sandbox guard" in report.reason
    assert report.attempts == 1


def test_sandbox_install_error_is_inconclusive(tmp_path):
    class BrokenSandbox(Sandbox):
        def ensure_env(self, package: str, version: str):
            raise SandboxError("pip install failed in test")

    def planner(prompt, previous):
        return make_plan(FAIL_SCRIPT)

    wf = make_workflow(
        tmp_path,
        planner,
        max_attempts=1,
        sandbox=BrokenSandbox(
            tmp_path / "out" / "_sandboxes",
            tmp_path / "out" / "_envs",
            python_override=sys.executable,
        ),
    )
    report = wf.run()
    assert report.verdict == Verdict.INCONCLUSIVE
    assert "pip install failed in test" in report.reason


def test_pin_override_is_recorded(tmp_path):
    def planner(prompt, previous):
        return make_plan(FAIL_SCRIPT, package="otherpkg", version="0.0.1")

    wf = make_workflow(tmp_path, planner, max_attempts=1)
    report = wf.run()
    assert report.package == "openminion"
    assert report.version == "0.1.27"
    assert any("pinned to openminion==0.1.27" in note for note in report.notes)


def test_planning_failure_retries_then_succeeds(tmp_path):
    calls = {"n": 0}

    def planner(prompt, previous):
        calls["n"] += 1
        if calls["n"] == 1:
            raise PlanDraftError("planner returned invalid ReproPlan JSON: bad", raw_text="{bad")
        return make_plan(FAIL_SCRIPT)

    wf = make_workflow(tmp_path, planner, max_attempts=2)
    report = wf.run()
    assert report.verdict == Verdict.REPRODUCED
    assert report.attempts == 2
    assert report.attempts_detail[0]["phase"] == "planning"
    assert report.attempts_detail[0]["verdict"] == "INCONCLUSIVE"
    assert report.attempts_detail[1]["verdict"] == "REPRODUCED"
    invalid = json.loads(
        (tmp_path / "out" / "1219" / "attempts" / "attempt-1.json").read_text(encoding="utf-8")
    )
    assert invalid["phase"] == "planning"
    assert "raw_text" in invalid


def test_deterministic_parent_rerun_when_agents_disabled(tmp_path):
    def planner(prompt, previous):
        return make_plan(FAIL_SCRIPT)

    wf = make_workflow(tmp_path, planner, max_attempts=1, enable_verifier=True)
    report = wf.run()
    assert report.verdict == Verdict.REPRODUCED
    assert report.determinism is not None
    assert report.determinism.runs == 2
    assert report.determinism.identical is True
    assert report.determinism.second_exit_code == 1
    assert report.extras["verifier"]["second_run_source"] == "deterministic-fallback"
    assert (tmp_path / "out" / "1219" / "run2.log").exists()


def test_nondeterministic_rerun_downgrades_to_inconclusive(tmp_path):
    class TogglingSandbox(Sandbox):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.calls = 0

        def run_script(self, python, sandbox_dir, script, timeout_s, log_path=None):
            self.calls += 1
            if self.calls == 1:
                return RunResult(
                    exit_code=1,
                    stderr="AssertionError: fake bug reproduced",
                    duration_s=0.01,
                    script_sha256="a" * 64,
                )
            return RunResult(
                exit_code=0,
                stdout="OK: bug not reproduced",
                duration_s=0.01,
                script_sha256="a" * 64,
            )

    def planner(prompt, previous):
        return make_plan(FAIL_SCRIPT)

    wf = make_workflow(
        tmp_path,
        planner,
        max_attempts=1,
        enable_verifier=True,
        sandbox=TogglingSandbox(
            tmp_path / "out" / "_sandboxes",
            tmp_path / "out" / "_envs",
            python_override=sys.executable,
        ),
    )
    report = wf.run()
    assert report.verdict == Verdict.INCONCLUSIVE
    assert "determinism re-run did not" in report.reason
    assert report.determinism.identical is False
    assert report.attempts == 1


def test_fallback_planner_is_not_used_when_primary_succeeds(tmp_path):
    def planner(prompt, previous):
        return make_plan(FAIL_SCRIPT)

    wf = make_workflow(tmp_path, planner, max_attempts=1)
    report = wf.run()
    assert "fallback" not in report.extras
    assert report.verdict == Verdict.REPRODUCED


def test_is_rate_limit_error_helper():
    class DummyError(Exception):
        code = "RATE_LIMITED"

    assert is_rate_limit_error(DummyError("openai rate limited: HTTP 429")) is True
    assert is_rate_limit_error(RuntimeError("HTTP 429 Too Many Requests")) is True
    assert is_rate_limit_error(RuntimeError("invalid api key")) is False


def test_recover_plan_from_text_strips_prefix_and_maps_keys():
    raw = (
        'openminion: {"schema_version": "1.0", "package": {"name": '
        '"openminion", "version": "0.1.27"}, "objective": "bug", '
        '"script": "assert 1 == 2", "expected_assertion": "fails"}'
    )
    plan = recover_plan_from_text(raw)
    assert plan is not None
    assert plan.package == "openminion"
    assert plan.script == "assert 1 == 2"
    assert plan.criteria[0].kind == "exit_nonzero"


def test_recover_plan_from_text_returns_none_for_garbage():
    assert recover_plan_from_text("not json at all") is None
    assert recover_plan_from_text('{"foo": "bar"}') is None
    assert recover_plan_from_text("") is None
