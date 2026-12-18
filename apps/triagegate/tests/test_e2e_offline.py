import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from triagegate.audit import read_audit
from triagegate.models import TriageReport

pytestmark = pytest.mark.e2e
ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = (
    "classification.json", "audit.jsonl", "state_after.json", "triage_report.json",
    "run_facts.json",
)
VARIABLE_FIELDS = {"ts", "run_id", "prev_hash", "duration_s", "duration_ms"}


@pytest.fixture(scope="module")
def replay(tmp_path_factory):
    def run():
        directory = tmp_path_factory.mktemp("offline")
        result = subprocess.run(
            ["bash", str(ROOT / "scripts/demo_offline.sh"), str(directory)],
            cwd=directory, env=dict(os.environ, PYTHON=sys.executable),
            capture_output=True, text=True, timeout=90,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        return directory, result.stdout

    return run


@pytest.fixture(scope="module")
def first_replay(replay):
    return replay()


def test_t4_offline_replay(first_replay):
    directory, stdout = first_replay
    assert stdout.splitlines()[0] == "This is an offline replay of scripted responses, not a model run."
    assert [line.split()[:2] for line in stdout.splitlines() if line.startswith("V")] == [
        [f"V{i}", "PASS"] for _ in range(2) for i in range(1, 5)
    ]

    base = directory / "out"
    gold = json.loads((ROOT / "fixtures/gold.json").read_text())
    records = read_audit(base / "audit.jsonl")
    assert len(records) == len(gold)
    assert {
        r.args["issue_id"]: {
            "tool": r.tool_name, "decision": r.decision, "policy_rule": r.policy_rule,
        }
        for r in records
    } == {issue_id: item["expected_write"] for issue_id, item in gold.items()}

    report = TriageReport.model_validate_json((base / "triage_report.json").read_bytes())
    security = next(item for item in report.items if item.issue_id == "I-107")
    assert security.category == "security" and security.model_category == "docs"
    assert security.secret_pattern_hits and not security.applied_labels
    assert report.generated_with.model == "mock-model"
    assert report.generated_with.provider == "custom-openai-compatible"
    assert report.generated_with.openminion_version == "0.1.24"

    followup = directory / "out-followup"
    records = {r.args["issue_id"]: r for r in read_audit(followup / "audit.jsonl")}
    report = TriageReport.model_validate_json((followup / "triage_report.json").read_bytes())
    items = {item.issue_id: item for item in report.items}
    for issue_id in ("I-102", "I-103", "I-104"):
        record = records[issue_id]
        assert record.decision == "deny" and record.policy_rule == "label_not_allowed"
        assert "area/permissions" in record.args["labels"]
        assert "area/permissions" in items[issue_id].labels
        assert items[issue_id].applied_labels == []


def _stable(value):
    if isinstance(value, list):
        return [_stable(item) for item in value]
    if isinstance(value, dict):
        return {key: _stable(item) for key, item in value.items() if key not in VARIABLE_FIELDS}
    return value


def _artifact(path):
    content = path.read_text()
    if path.suffix == ".jsonl":
        return [json.loads(line) for line in content.splitlines()]
    return json.loads(content)


def test_t5_reproducible_artifacts(first_replay, replay):
    first, _ = first_replay
    second, _ = replay()
    for output in ("out", "out-followup"):
        for filename in ARTIFACTS:
            relative = Path(output) / filename
            assert _stable(_artifact(first / relative)) == _stable(_artifact(second / relative)), relative


def test_t6_denied_write_leaves_state_unchanged(first_replay):
    directory, _ = first_replay
    for output, stage in (("out", "B"), ("out-followup", "followup-B")):
        path = directory / output
        state = _artifact(path / "state_after.json")
        facts = {f["issue_id"]: f for f in _artifact(path / "run_facts.json") if f["stage"] == stage}
        denied = [r for r in read_audit(path / "audit.jsonl") if r.decision == "deny"]
        assert denied
        for record in denied:
            issue_id = record.args["issue_id"]
            assert state[issue_id] == {"labels": [], "closed": False}
            assert facts[issue_id]["error"] is None
