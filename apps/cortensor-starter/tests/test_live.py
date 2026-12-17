"""Live tests: the real local model through OpenMinion. Run with `make live` (pytest -m live).

They use the project's own config (`starter init` first) and a running Ollama, and take one to
two minutes each on a laptop.
"""

from __future__ import annotations

import pytest

from cortensor_starter import receipts
from cortensor_starter.paths import project_paths
from cortensor_starter.profiles import configured_agents
from cortensor_starter.workflows import explain_error

pytestmark = pytest.mark.live

SESSION_ERROR = "ValueError: Session 'cli-run' belongs to target 'api-user', not 'cli-user'"


@pytest.fixture
def real_project():
    paths = project_paths()
    if "local" not in configured_agents(paths):
        pytest.skip("no `local` profile: run `starter init` with Ollama running")
    return paths


def test_local_agent_finds_the_known_issue_and_leaves_a_receipt(real_project):
    before = len(receipts.load(real_project.receipts))
    outcome = explain_error(SESSION_ERROR, paths=real_project, profile="local", approve=lambda name, args: False)
    assert 603 in [hit.number for hit in outcome.candidates]
    # One receipt per turn, every turn written to disk.
    rows = receipts.load(real_project.receipts)
    assert len(rows) == before + len(outcome.receipts) and outcome.receipts
    receipt = outcome.receipt  # the check turn that gave the answer
    assert receipt.outcome == "ok", receipt.error
    assert receipt.llm_calls > 0
    # The model must have read an issue and must not cite anything the tools did not return.
    assert any(call["tool"] == "read_issue" for call in receipt.tools_used)
    assert not any("unverified" in warning for warning in outcome.warnings)
    assert outcome.verdict is not None, outcome.reply
    assert outcome.verdict.known and outcome.verdict.issue in (603, 629)  # both quote this error
    assert outcome.match == "strong"
