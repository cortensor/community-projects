import json
from pathlib import Path

import pytest

from replay import replay


def capture():
    file = Path(__file__).parents[1] / "examples" / "issue-1236.json"
    return json.loads(file.read_text(encoding="utf-8"))


def test_live_capture_is_replayable():
    assert replay(capture()).verdict == "GO"


@pytest.mark.parametrize("field", ["assignee", "wrong_issue", "truncated", "failed", "fallback", "counts"])
def test_replay_rejects_inconsistent_evidence(field):
    record = capture()
    if field == "assignee":
        record["issue"]["assignees"] = ["reviewer"]
    elif field == "wrong_issue":
        record["issue"]["issue_number"] += 1
    elif field == "truncated":
        record["raw_llm_reply"] = record["raw_llm_reply"][:20]
    elif field == "failed":
        record["runtime"]["turns"][-1]["run_state"] = "failed"
    elif field == "fallback":
        record["verdict_source"] = "RULE_FALLBACK"
    else:
        record["verification"]["rule_comments"] += 1
    with pytest.raises(ValueError):
        replay(record)
