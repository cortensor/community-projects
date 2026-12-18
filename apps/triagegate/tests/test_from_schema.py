import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from triagegate import agent_factory
from triagegate.cli import main
from triagegate.models import GeneratedWith, ModelTriage

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("form", ["dir", "file", "missing-field", "invalid-version", "missing-path"])
def test_t9_from_schema(form, tmp_path, monkeypatch):
    prior = tmp_path / "triage_report.json"
    payload = {
        "schema_version": "1", "session_id": "before",
        "items": [{"issue_id": "I-102", "labels": ["old-proposed"], "applied_labels": ["old-applied"]}],
    }
    if form == "missing-field":
        del payload["items"][0]["issue_id"]
    if form == "invalid-version":
        payload["schema_version"] = "2"
    if form != "missing-path":
        prior.write_text(json.dumps(payload))

    calls = []

    class FakeAgent:
        def __init__(self, **options):
            self.options = options

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def run(self, message, **kwargs):
            calls.append(message)
            assert self.options["session_id"] == "after"
            assert self.options["output_type"] is ModelTriage
            reads = {tool.tool_decl.name: tool for tool in self.options["tools"]}
            fixture = json.loads((ROOT / "fixtures/issues.json").read_text())
            issue = next(item for item in fixture if item["id"] == "I-102")
            assert reads["read_issue"]("I-102") == f"I-102: {issue['title']}\n\n{issue['body']}"
            return SimpleNamespace(
                output=ModelTriage(issue_id="I-102", category="docs"),
                run_id=None, stats={}, run_state="completed", metadata={},
            )

    monkeypatch.setattr(agent_factory, "Agent", FakeAgent)
    monkeypatch.setattr(agent_factory.AgentFactory, "generated_with", lambda self: GeneratedWith())
    out = tmp_path / "out"
    status = main([
        "run", "--issues", str(ROOT / "fixtures/issues.json"),
        "--policy", str(ROOT / "policies/demo.json"),
        "--patterns", str(ROOT / "policies/secret_patterns.json"),
        "--session", "after", "--out", str(out), "--followup", "A new rule",
        "--from", str(tmp_path if form == "dir" else prior),
    ])
    if form in ("dir", "file"):
        assert status == 0
        assert len(calls) == 1
        message = calls[0]
        assert message.startswith("[triagegate stage=A issue=I-102 mode=followup]\n")
        assert all(text in message for text in ("A new rule", "old-proposed", "old-applied"))
        report = json.loads((out / "triage_report.json").read_text())
        assert [item["issue_id"] for item in report["items"]] == ["I-102"]
        assert report["items"][0]["applied_labels"] == []
    else:
        assert status == 1
        assert calls == []
        assert not out.exists()
